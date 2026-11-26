# -*- coding: utf-8 -*-
"""ПОЧИНКА ДЫР В ЧУЖОЙ ЛЕНТЕ: СПРОСИТЬ У ФИДА РОВНО ПРОПУЩЕННЫЕ ЧАСЫ.

ЧТО ЭТО ЗА ДЫРЫ. Загрузка идёт почасовыми файлами, и часть запросов
поставщик отбил (429/503 после четырёх попыток). В склеенной ленте такой
отказ виден безошибочно: дыра начинается в XX:59:5x и кончается ровно в
XX:00:00, то есть ровно по границам часового файла. Настоящее закрытие
рынка выглядит иначе - оно длится сутками и стоит на календарных
праздниках.

ПОЧЕМУ НЕ ПЕРЕКАЧАТЬ МЕСЯЦ ЦЕЛИКОМ. Можно, но это 80 минут против 20
секунд, и всё это время делится с загрузкой следующих пар. Дороже - только
если бы мы не умели попасть в нужный час, а мы умеем: дыра сама называет
свои часы.

ПОЧЕМУ НЕ import_csv_export. Он СТИРАЕТ в кэше всё между первым и последним
тиком импортируемого файла ("доверяем свежей выгрузке на её отрезке"). Для
месяца это верно, для россыпи починок по четырём годам это стёрло бы ленту
целиком: первый восстановленный час в 2022-м, последний в 2026-м. Поэтому
вливание идёт потоком, вставкой в отсортированное место, и трогает ровно
те часы, где тиков нет вовсе.

ПРАЗДНИКИ ТОЖЕ СПРАШИВАЮТСЯ, И ЭТО НАРОЧНО. Рождество и Новый год стоят
162 часа из 266 - их легко было бы объявить настоящим закрытием по
календарю и не проверять. Но правило проекта - спрашивать источник,
который ОБЯЗАН ответить: тридцать секунд запросов превращают допущение
"там праздник" в измерение "фид отдаёт пусто". Разница в том, что второе
можно подписать.

ЗАПУСК:
    python -X utf8 scripts/duka_repair_gaps.py --self-test
    set NEVOD_TICK_CACHE_DIR=...\\tick_cache_duka
    python -X utf8 scripts/duka_repair_gaps.py EURUSD 2022-06-01 2026-07-15
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

BATCH = 2_000_000
HOUR = dt.timedelta(hours=1)


def empty_broker_hours(gaps, window_from=None):
    """Часы серверного времени, в которых у ленты нет ни одного тика.

    detect_gaps отдаёт дыру как ПАРУ СОСЕДНИХ ТИКОВ: start - последний тик
    перед пустотой, end - первый после. Значит пустые часы это от часа,
    следующего за часом start, до часа, предшествующего часу end. Для
    краевой дыры в голове окна start это сама граница окна, и час start
    тоже пуст.
    """
    import pandas as pd
    out = set()
    for g in gaps:
        lo = pd.Timestamp(g["start"]).to_pydatetime().replace(
            minute=0, second=0, microsecond=0)
        hi = pd.Timestamp(g["end"]).to_pydatetime().replace(
            minute=0, second=0, microsecond=0)
        first = lo if g.get("edge") == "head" else lo + HOUR
        h = first
        while h < hi:
            if window_from is None or h >= window_from:
                out.add(h)
            h += HOUR
    return out


def utc_jobs_for(broker_hours, offset_fn):
    """[(дата, час)] в UTC, которые фид отдаст под эти серверные часы.

    Сдвиг известен как функция UTC-времени, поэтому обращаем перебором
    двух возможных значений, а не вычитанием: около самого перевода часов
    вычитание даёт час, который в серверное время не отображается вовсе.
    """
    jobs = set()
    for b in broker_hours:
        for shift in (2, 3):
            u = b - dt.timedelta(hours=shift)
            if offset_fn(u) == shift:
                jobs.add((u.date(), u.hour))
    return sorted(jobs)


#: ЧАСЫ UTC, В КОТОРЫЕ ОТКРЫВАЕТСЯ НЕДЕЛЯ. Загрузчик перебирает только
#: будни (d.weekday() < 5), а рынок открывается ВОСКРЕСЕНЬЕ ВЕЧЕРОМ по
#: Гринвичу - и эти часы по времени брокера попадают уже в понедельник.
#: Найдено 22.09.2026 сверкой часовых баров с нашей лентой: у нас было
#: 743 бара, которых нет у чужой, и 568 из них - понедельник 00-02, каждую
#: неделю окна. Дырой это не выглядит ВОВСЕ: detect_gaps выбрасывает
#: недельное закрытие целиком, поэтому недостача внутри него невидима.
WEEK_OPEN_UTC = (20, 21, 22, 23)


def sunday_jobs(date_from, date_to, hours=WEEK_OPEN_UTC):
    """[(дата, час)] воскресных вечеров UTC внутри окна."""
    out = []
    d = date_from.date()
    d += dt.timedelta(days=(6 - d.weekday()) % 7)
    while d < date_to.date():
        out.extend((d, h) for h in hours)
        d += dt.timedelta(days=7)
    return out


def occupied_hours(parquet_path):
    """Часы серверного времени, в которых у ленты ЕСТЬ хотя бы один тик."""
    import numpy as np
    import pyarrow.parquet as pq
    out = set()
    pf = pq.ParquetFile(parquet_path)
    for batch in pf.iter_batches(batch_size=BATCH, columns=["time"]):
        t = batch.column("time").to_numpy(zero_copy_only=False)
        for v in np.unique(t.astype("datetime64[h]")):
            out.add(v.astype("datetime64[s]").item())
    return out


def week_open(symbol, date_from, date_to, cache_dir, verbose=True,
              rate=None, workers=None):
    """Добрать часы открытия недели - те, что загрузчик не спрашивал.

    Отдельный ход, а не часть обычной починки: эти часы НЕ дыры. Они лежат
    внутри недельного закрытия, которое detect_gaps выбрасывает как
    рутинное, поэтому ни один отчёт о качестве их не покажет. Нашлись
    только сверкой баров с нашей лентой.
    """
    import pyarrow.parquet as pq
    from python_bridge import tick_cache
    import fetch_dukascopy_ticks as F

    path = tick_cache._cache_path(symbol, date_from, date_to, cache_dir)
    if not os.path.exists(path):
        raise SystemExit("[открытие] ОТКАЗ: нет склеенного окна %s"
                         % os.path.basename(path))
    have = occupied_hours(path)
    jobs = sunday_jobs(date_from, date_to)
    if verbose:
        print("[открытие] %s: воскресений %d, запросов %d, занятых часов в "
              "ленте %d" % (symbol, len(jobs) // len(WEEK_OPEN_UTC), len(jobs),
                            len(have)), flush=True)
    ticks, state = fetch_jobs(symbol, jobs, rate=rate, workers=workers,
                              verbose=verbose)
    if verbose:
        print("[открытие] фид: с тиками %d часов, пусто %d, отбито %d, тиков %d"
              % (state["ok"], state["empty"], state["refused"], len(ticks)),
              flush=True)
    fresh = {t[0].replace(minute=0, second=0, microsecond=0) for t in ticks}
    keep_hours = fresh - have
    if verbose:
        print("[открытие] часов, которых у ленты не было: %d из %d"
              % (len(keep_hours), len(fresh)), flush=True)
    if not keep_hours:
        return {"recovered": 0, "hours_filled": 0, "hours_asked": len(jobs)}

    tmp = path + ".weekopen"
    written, outside = splice_stream(path, ticks, tmp, keep_hours)
    os.replace(tmp, path)
    for suffix, _ in tick_cache._SIDECARS:
        try:
            os.remove(path + suffix)
        except OSError:
            pass
    times = pq.read_table(path, columns=["time"])["time"].to_pandas().values
    left = tick_cache.detect_gaps(times, date_from=date_from, date_to=date_to)
    fresh_q = tick_cache._quality_from_gaps(symbol, left, date_from, date_to)
    fresh_q["source_utc_offset_hours"] = 0.0
    fresh_q["source"] = "dukascopy"
    fresh_q["week_open_hours_added"] = len(keep_hours)
    tick_cache._write_quality(path, fresh_q)
    return {"recovered": written, "dropped_busy": outside,
            "hours_filled": len(keep_hours), "hours_asked": len(jobs),
            "gaps_after": len(left), "ticks_total": len(times),
            "bad_after": fresh_q["bad_data_percent"]}


def sweep_jobs(date_from, date_to, occupied, offset_fn):
    """Все часы, которые фид МОЖЕТ отдать и которых у ленты нет.

    ПОЧЕМУ НЕ ПО ОТЧЁТУ О ДЫРАХ. Отчёт их не показывает, и это не оплошность
    отчёта: detect_gaps прогоняет находки через _drop_routine_daily_gaps,
    который выбрасывает дыру, если её ЧАСОВОЙ УЗОР повторился достаточно
    часто - так он снимает ежедневный перерыв брокера. На четырёхлетнем окне
    россыпь одночасовых недостач набирает этот порог и исчезает из отчёта
    целиком. Поймано 22.09.2026 мини-прогоном: у чужой ленты на 2024-03-01
    нет часов 10, 12, 14, 15 и 19, а отчёт за всё окно показывал шесть дыр,
    все праздничные. На семинедельном срезе те же дыры появились - порог не
    набрался.

    Поэтому судить надо ЛЕНТУ, а не отчёт: занятые часы читаются из самих
    тиков, а спрашивается всё остальное. Пустой ответ фида - это измерение
    ("там нечего брать"), а не допущение.
    """
    jobs = []
    d = date_from.date()
    while d < date_to.date():
        hours = range(24) if d.weekday() < 5 else (
            WEEK_OPEN_UTC if d.weekday() == 6 else ())
        for h in hours:
            u = dt.datetime(d.year, d.month, d.day, h)
            b_ = u + dt.timedelta(hours=offset_fn(u))
            if b_ < date_from or b_ >= date_to:
                continue
            if b_ not in occupied:
                jobs.append((d, h))
        d += dt.timedelta(days=1)
    return jobs


def sweep(symbol, date_from, date_to, cache_dir, verbose=True,
          rate=None, workers=None):
    """Спросить у фида КАЖДЫЙ час, которого у ленты нет. Полная выверка."""
    import pyarrow.parquet as pq
    from python_bridge import tick_cache
    import fetch_dukascopy_ticks as F

    path = tick_cache._cache_path(symbol, date_from, date_to, cache_dir)
    if not os.path.exists(path):
        raise SystemExit("[выверка] ОТКАЗ: нет склеенного окна %s"
                         % os.path.basename(path))
    have = occupied_hours(path)
    jobs = sweep_jobs(date_from, date_to, have, F.broker_offset_hours)
    if verbose:
        print("[выверка] %s: занятых часов %d, спрашиваем %d"
              % (symbol, len(have), len(jobs)), flush=True)
    if not jobs:
        print("[выверка] спрашивать нечего - лента полна")
        return {"hours_asked": 0, "hours_filled": 0, "recovered": 0}
    ticks, state = fetch_jobs(symbol, jobs, rate=rate, workers=workers,
                              verbose=verbose)
    fresh = {t[0].replace(minute=0, second=0, microsecond=0) for t in ticks}
    keep_hours = fresh - have
    if verbose:
        print("[выверка] фид: с тиками %d часов, пусто %d, отбито %d; новых "
              "часов %d, тиков %d" % (state["ok"], state["empty"],
                                      state["refused"], len(keep_hours),
                                      len(ticks)), flush=True)
    if not keep_hours:
        return {"hours_asked": len(jobs), "hours_filled": 0, "recovered": 0,
                "refused": state["refused"]}
    tmp = path + ".sweeping"
    written, outside = splice_stream(path, ticks, tmp, keep_hours)
    os.replace(tmp, path)
    for suffix, _ in tick_cache._SIDECARS:
        try:
            os.remove(path + suffix)
        except OSError:
            pass
    times = pq.read_table(path, columns=["time"])["time"].to_pandas().values
    left = tick_cache.detect_gaps(times, date_from=date_from, date_to=date_to)
    q = tick_cache._quality_from_gaps(symbol, left, date_from, date_to)
    q["source_utc_offset_hours"] = 0.0
    q["source"] = "dukascopy"
    q["swept_hours_added"] = len(keep_hours)
    tick_cache._write_quality(path, q)
    return {"hours_asked": len(jobs), "hours_filled": len(keep_hours),
            "recovered": written, "dropped_busy": outside,
            "refused": state["refused"], "gaps_after": len(left),
            "ticks_total": len(times), "bad_after": q["bad_data_percent"]}


#: ПОВТОР ОТБИТЫХ ЧАСОВ (T-508, 01.10). Фид под нагрузкой рвёт соединения и отвечает 5xx: на ночной подписи якорей два потока дали 1-3% отбитых часов, четыре -
#: 8%, а окно подписывается только когда НЕ отбит ни один час (неотвеченный час нельзя записать как "спросили, пусто"). Поэтому отбитые часы спрашиваются ещё
#: раз, по одному потоку и с нарастающей паузой: час остаётся отбитым, только если не ответили и повторы. Правило не смягчено - отбитый остаётся отбитым.
EXTRA_ROUNDS = 3
EXTRA_PAUSE = 15.0
#: Ответ на час приходит за секунды (8-30 КБ); соединение, которое молчит дольше, зависло (py-spy 01.10: все потоки стояли в ssl read, по 45 с на попытку и четыре
#: попытки на час = до трёх минут на ОДИН зависший час). 20 с хватает с запасом, а зависший запрос отпускается вдвое раньше.
CONN_TIMEOUT = 20.0


def fetch_jobs(symbol, jobs, rate=None, workers=None, verbose=True, extra_rounds=None, extra_pause=None):
    """Тики за перечисленные часы UTC. Тот же ограничитель темпа, что и у
    полной загрузки - поставщик не отличает починку от закачки."""
    import threading
    import time
    import http.client
    from concurrent.futures import ThreadPoolExecutor
    import fetch_dukascopy_ticks as F

    rate = F.RATE_PER_SEC if rate is None else rate
    workers = F.WORKERS if workers is None else workers
    point = F.point_size(symbol)
    bucket = F._Bucket(rate)
    local = threading.local()
    lock = threading.Lock()
    state = {"ok": 0, "empty": 0, "refused": 0}
    refused_jobs = []

    def one(job):
        d, h = job
        path = "/datafeed/%s/%04d/%02d/%02d/%02dh_ticks.bi5" % (
            symbol, d.year, d.month - 1, d.day, h)
        for attempt in range(F.RETRIES):
            bucket.take()
            conn = getattr(local, "conn", None)
            if conn is None:
                conn = local.conn = http.client.HTTPSConnection(F.HOST, timeout=CONN_TIMEOUT)
            try:
                st, body = F._get(conn, path)
            except Exception:                            # noqa: BLE001
                try:
                    conn.close()
                except Exception:                        # noqa: BLE001
                    pass
                local.conn = None
                time.sleep(F.BACKOFF * (attempt + 1))
                continue
            if st == 200:
                try:
                    part = F.decode_hour(body, point, dt.datetime(d.year, d.month, d.day, h))
                except F.BadHourBody:                    # truncated / HTML 200 body: a failed attempt, retry
                    time.sleep(F.BACKOFF * (attempt + 1))
                    continue
                with lock:
                    if part:
                        state["ok"] += 1
                    else:
                        state["empty"] += 1
                return part
            if st == 404:
                with lock:
                    state["empty"] += 1
                return []
            time.sleep(F.BACKOFF * (attempt + 1))
        with lock:
            state["refused"] += 1
            refused_jobs.append(job)
        return []

    ticks = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for i, part in enumerate(ex.map(one, jobs), 1):
            ticks.extend(part)
            if verbose and i % 200 == 0:
                print("[починка] часов %d/%d, тиков %d"
                      % (i, len(jobs), len(ticks)), flush=True)
    for rnd in range(EXTRA_ROUNDS if extra_rounds is None else extra_rounds):
        if not refused_jobs:
            break
        again, refused_jobs[:] = list(refused_jobs), []
        state["refused"] -= len(again)
        time.sleep((EXTRA_PAUSE if extra_pause is None else extra_pause) * (rnd + 1))
        # fleet-policy-exempt: not a compute pool - the retry round of the hours the server refused is ONE serial network-fetch thread by design (a single polite
        # connection towards the data server), it takes no local cores (T-508 repair of the Dukascopy gaps)
        with ThreadPoolExecutor(max_workers=1) as ex:
            for part in ex.map(one, again):
                ticks.extend(part)
        if verbose:
            print("[починка] повтор отбитых, раунд %d: было %d, осталось %d%s" % (
                rnd + 1, len(again), len(refused_jobs), (" (%s)" % ", ".join("%s %02dh" % (j[0], j[1]) for j in sorted(refused_jobs)[:12])) if refused_jobs else ""), flush=True)
    ticks.sort(key=lambda x: x[0])
    return ticks, state


def splice_stream(src_path, extra, out_path, keep_hours):
    """Влить восстановленные тики в ленту потоком, не поднимая её в память.

    extra отсортирован; keep_hours - множество ПУСТЫХ часов, и только в них
    вставка разрешена. Это и есть защита от порчи: в час, где тики уже есть,
    ничего не попадёт, а значит одинаковый тик не появится дважды (класс
    порчи, из-за которого в проекте запрещён сквозной drop_duplicates).
    """
    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as pq

    keep = [t for t in extra
            if t[0].replace(minute=0, second=0, microsecond=0) in keep_hours]
    times = pa.array([t[0] for t in keep], type=pa.timestamp("ns"))
    bids = pa.array([t[1] for t in keep], type=pa.float64())
    asks = pa.array([t[2] for t in keep], type=pa.float64())
    stamps = np.array([np.datetime64(t[0], "ns") for t in keep],
                      dtype="datetime64[ns]")

    pf = pq.ParquetFile(src_path)
    schema = pf.schema_arrow
    writer = pq.ParquetWriter(out_path, schema)
    pos, n, written = 0, len(keep), 0

    def emit(a, b):
        """Восстановленные тики [a, b) - отдельной пачкой."""
        nonlocal written
        if b > a:
            writer.write_batch(pa.RecordBatch.from_arrays(
                [times[a:b], bids[a:b], asks[a:b]], schema=schema))
            written += b - a

    try:
        for batch in pf.iter_batches(batch_size=BATCH, columns=["time", "bid", "ask"]):
            # ВСТАВКА ИДЁТ ВНУТРЬ ПАЧКИ, А НЕ ПО ЕЁ КРАЯМ. Первая версия
            # сливала только те тики, что раньше НАЧАЛА пачки, а остальные
            # сбрасывала в хвост файла - на настоящей ленте пачка это
            # неделя, и все починки внутри недели уехали бы в конец, сломав
            # порядок времени. Самопроверка 5 ловит ровно это.
            bt = batch.column("time").to_numpy(zero_copy_only=False)
            m = batch.num_rows
            hi = pos + int(np.searchsorted(stamps[pos:n], bt[m - 1], side="right"))
            if hi <= pos:
                writer.write_batch(batch)
                continue
            where = np.searchsorted(bt, stamps[pos:hi], side="left")
            prev, k = 0, pos
            while k < hi:
                cut = int(where[k - pos])
                j = k
                while j < hi and int(where[j - pos]) == cut:
                    j += 1
                if cut > prev:
                    writer.write_batch(batch.slice(prev, cut - prev))
                    prev = cut
                emit(k, j)
                k = j
            if prev < m:
                writer.write_batch(batch.slice(prev, m - prev))
            pos = hi
        emit(pos, n)
    finally:
        writer.close()
    return written, len(extra) - len(keep)


def repair(symbol, date_from, date_to, cache_dir, verbose=True,
           rate=None, workers=None):
    import pyarrow.parquet as pq
    from python_bridge import tick_cache
    import fetch_dukascopy_ticks as F

    path = tick_cache._cache_path(symbol, date_from, date_to, cache_dir)
    if not os.path.exists(path):
        raise SystemExit("[починка] ОТКАЗ: нет склеенного окна %s - сначала "
                         "scripts/duka_merge_window.py" % os.path.basename(path))
    with open(tick_cache._quality_path(path), encoding="utf-8") as f:
        quality = json.load(f)
    gaps = quality.get("gaps") or []
    if not gaps:
        print("[починка] дыр нет, чинить нечего")
        return {"recovered": 0, "hours_asked": 0, "hours_filled": 0}

    hours = empty_broker_hours(gaps, window_from=date_from)
    jobs = utc_jobs_for(hours, F.broker_offset_hours)
    if verbose:
        print("[починка] %s: дыр %d, пустых часов %d, запросов к фиду %d"
              % (symbol, len(gaps), len(hours), len(jobs)), flush=True)

    ticks, state = fetch_jobs(symbol, jobs, verbose=verbose, rate=rate,
                               workers=workers)
    if verbose:
        print("[починка] фид: с тиками %d часов, пусто %d, отбито %d, тиков %d"
              % (state["ok"], state["empty"], state["refused"], len(ticks)),
              flush=True)
    if not ticks:
        print("[починка] фид не отдал НИ ОДНОГО тика в дыры - значит дыры "
              "настоящие, и ленту надо подписывать, а не чинить")
        return {"recovered": 0, "hours_asked": len(jobs), "hours_filled": 0,
                "refused": state["refused"]}

    tmp = path + ".repairing"
    written, outside = splice_stream(path, ticks, tmp, hours)
    if outside and verbose:
        print("[починка] отброшено %d тиков, попавших в НЕпустые часы "
              "(защита от двойника)" % outside, flush=True)
    os.replace(tmp, path)
    for suffix, _ in tick_cache._SIDECARS:
        try:
            os.remove(path + suffix)
        except OSError:
            pass

    times = pq.read_table(path, columns=["time"])["time"].to_pandas().values
    left = tick_cache.detect_gaps(times, date_from=date_from, date_to=date_to)
    fresh = tick_cache._quality_from_gaps(symbol, left, date_from, date_to)
    fresh["source_utc_offset_hours"] = quality.get("source_utc_offset_hours", 0.0)
    fresh["source"] = quality.get("source", "dukascopy")
    fresh["repaired_hours"] = len(hours)
    tick_cache._write_quality(path, fresh)

    filled = len(hours) - len(empty_broker_hours(left, window_from=date_from))
    return {"recovered": written, "hours_asked": len(jobs),
            "hours_filled": filled, "gaps_before": len(gaps),
            "gaps_after": len(left), "ticks_total": len(times),
            "bad_before": quality["bad_data_percent"],
            "bad_after": fresh["bad_data_percent"],
            "refused": state["refused"]}


def repair_until_answered(symbol, date_from, date_to, cache_dir, passes=2, **kw) -> dict:
    """The T-470 procedure's repair step, FAIL-CLOSED (cloud review 29.09, T-490): ask the feed about the holes up to
    `passes` times and return the last result as soon as a pass ends with NO refused hours. An hour the feed REFUSED was
    not answered at all - stamping the window afterwards would record "asked, empty" on an hour nobody got an answer
    for (2008: 7 refused). So when refused hours remain after the last pass this raises: the step is resumable, the
    window stays unsigned, and the next run asks again."""
    res = {}
    for _pass in range(passes):
        res = repair(symbol, date_from, date_to, cache_dir, **kw) or {}
        if not res.get("refused"):
            return res
    raise SystemExit("[починка] %s %s..%s: после %d проходов фид всё ещё ОТБИВАЕТ %d часов - окно НЕ подписывается "
                     "(неотвеченный час нельзя записать как «спросили, пусто»); повторить позже"
                     % (symbol, str(date_from)[:10], str(date_to)[:10], passes, res.get("refused") or 0))


def _selftest() -> int:
    d = dt.datetime
    # 0. ПОВТОР ОТБИТЫХ ЧАСОВ: час, отбитый один раз, отвечает на втором круге; час, отбитый всегда, остаётся отбитым (правило не смягчено)
    import fetch_dukascopy_ticks as F0
    calls = {}
    real_get, real_retries, real_backoff = F0._get, F0.RETRIES, F0.BACKOFF

    def flaky(conn, path):
        calls[path] = calls.get(path, 0) + 1
        if "/2024/06/05/" in path:
            return 503, b""                                 # this day is refused for good
        if "/2024/06/03/" in path and calls[path] == 1:
            return 503, b""                                 # refused once, answered (an empty hour) afterwards
        return 200, b""
    F0._get, F0.RETRIES, F0.BACKOFF = flaky, 1, 0.0
    try:
        jobs0 = [(dt.date(2024, 7, 1), 7), (dt.date(2024, 7, 3), 7), (dt.date(2024, 7, 5), 7)]
        t0, st0 = fetch_jobs("EURUSD", jobs0, verbose=False, extra_rounds=2, extra_pause=0.0)
        assert st0["refused"] == 1 and st0["empty"] == 2 and t0 == [], st0           # June 5 stays refused, June 3 was recovered
        calls.clear()
        _t1, st1 = fetch_jobs("EURUSD", jobs0, verbose=False, extra_rounds=0, extra_pause=0.0)
        assert st1["refused"] == 2, st1                                              # without the extra rounds both are refused
    finally:
        F0._get, F0.RETRIES, F0.BACKOFF = real_get, real_retries, real_backoff
    # 1. ЧАСЫ ДЫРЫ. start - последний тик ПЕРЕД пустотой, end - первый
    #    ПОСЛЕ: пустые часы лежат строго между их часами.
    g = [{"start": "2024-07-01T06:59:57", "end": "2024-07-01T15:00:00",
          "duration_hours": 8.0}]
    h = empty_broker_hours(g)
    assert len(h) == 8, sorted(h)
    assert min(h) == d(2024, 7, 1, 7) and max(h) == d(2024, 7, 1, 14), sorted(h)

    # 2. КРАЕВАЯ ДЫРА В ГОЛОВЕ СЧИТАЕТСЯ ИНАЧЕ: её start и есть граница
    #    окна, тиков в этом часе нет тоже.
    g = [{"start": "2022-06-01T00:00:00", "end": "2022-06-01T03:00:00.157",
          "duration_hours": 3.0, "edge": "head"}]
    h = empty_broker_hours(g)
    assert sorted(h) == [d(2022, 6, 1, 0), d(2022, 6, 1, 1), d(2022, 6, 1, 2)], sorted(h)

    # 3. ОБРАЩЕНИЕ СДВИГА. Зимой серверный час 09:00 это 07:00 UTC, летом
    #    09:00 это 06:00 UTC - и ровно один из двух вариантов проходит
    #    проверку функцией сдвига.
    import fetch_dukascopy_ticks as F
    j = utc_jobs_for({d(2024, 1, 15, 9)}, F.broker_offset_hours)
    assert j == [(dt.date(2024, 1, 15), 7)], j
    j = utc_jobs_for({d(2024, 7, 15, 9)}, F.broker_offset_hours)
    assert j == [(dt.date(2024, 7, 15), 6)], j

    # 4. ЗАПРОСЫ НЕ ДУБЛИРУЮТСЯ: соседние часы дают соседние задания, и
    #    множество заданий ровно по числу часов.
    hh = {d(2024, 7, 1, 7) + dt.timedelta(hours=i) for i in range(8)}
    j = utc_jobs_for(hh, F.broker_offset_hours)
    assert len(j) == 8, j
    assert len(set(j)) == 8, j

    # 5. ВСТАВКА ТОЛЬКО В ПУСТЫЕ ЧАСЫ. Тик, попавший в час, где лента уже
    #    что-то имеет, обязан быть отброшен - иначе тот же тик ляжет
    #    дважды, и сквозной поиск двойников его не увидит.
    import tempfile
    import pandas as pd
    import pyarrow.parquet as pq
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "a.parquet")
        base = pd.DataFrame({
            "time": pd.to_datetime(["2024-07-01 06:00:00", "2024-07-01 15:00:00"]),
            "bid": [1.0, 2.0], "ask": [1.1, 2.1]})
        base.to_parquet(src, index=False)
        extra = [(d(2024, 7, 1, 7, 30), 1.5, 1.6),     # в пустой час - войдёт
                 (d(2024, 7, 1, 6, 30), 9.9, 9.9)]     # в занятый - не войдёт
        extra.sort(key=lambda x: x[0])
        out = os.path.join(tmp, "b.parquet")
        written, dropped = splice_stream(src, extra, out, {d(2024, 7, 1, 7)})
        assert (written, dropped) == (1, 1), (written, dropped)
        got = pq.read_table(out).to_pandas()
        assert len(got) == 3, got
        assert list(got["time"]) == sorted(got["time"]), got
        assert 9.9 not in list(got["bid"]), got

        # 5b. НЕСКОЛЬКО РАЗНЫХ МЕСТ ВСТАВКИ ВНУТРИ ОДНОЙ ПАЧКИ. Это тот
        #     случай, на котором первая версия ломала порядок времени:
        #     все починки уезжали в хвост файла.
        src2 = os.path.join(tmp, "c.parquet")
        base2 = pd.DataFrame({
            "time": pd.to_datetime(["2024-07-01 %02d:00:00" % h
                                     for h in (1, 3, 5, 7)]),
            "bid": [1.0, 3.0, 5.0, 7.0], "ask": [1.1, 3.1, 5.1, 7.1]})
        base2.to_parquet(src2, index=False)
        extra2 = [(d(2024, 7, 1, 2, 30), 2.5, 2.6),
                  (d(2024, 7, 1, 2, 40), 2.6, 2.7),
                  (d(2024, 7, 1, 4, 30), 4.5, 4.6),
                  (d(2024, 7, 1, 8, 30), 8.5, 8.6)]
        out2 = os.path.join(tmp, "d.parquet")
        w2, dr2 = splice_stream(src2, extra2, out2,
                                {d(2024, 7, 1, 2), d(2024, 7, 1, 4),
                                 d(2024, 7, 1, 8)})
        assert (w2, dr2) == (4, 0), (w2, dr2)
        got2 = pq.read_table(out2).to_pandas()
        assert len(got2) == 8, got2
        assert list(got2["time"]) == sorted(got2["time"]), got2
        assert list(got2["bid"]) == [1.0, 2.5, 2.6, 3.0, 4.5, 5.0, 7.0, 8.5], \
            list(got2["bid"])

        # 5c. ТО ЖЕ САМОЕ, НО ПАЧКАМИ ПО ДВЕ СТРОКИ. Настоящая лента идёт
        #     54 пачками, и вставка обязана попадать в нужную, а не в
        #     первую или последнюю.
        global BATCH
        was = BATCH
        try:
            BATCH = 2
            out3 = os.path.join(tmp, "e.parquet")
            w3, _ = splice_stream(src2, extra2, out3,
                                  {d(2024, 7, 1, 2), d(2024, 7, 1, 4),
                                   d(2024, 7, 1, 8)})
        finally:
            BATCH = was
        got3 = pq.read_table(out3).to_pandas()
        assert w3 == 4 and len(got3) == 8, (w3, got3)
        assert list(got3["bid"]) == list(got2["bid"]), list(got3["bid"])

    # 6. ОКНО ОБРЕЗАЕТ ЧАСЫ СЛЕВА: дыра до начала окна чинить нечего.
    g = [{"start": "2022-05-31T20:59:57", "end": "2022-06-01T03:00:00",
          "duration_hours": 6.0}]
    h = empty_broker_hours(g, window_from=d(2022, 6, 1))
    assert min(h) == d(2022, 6, 1, 0) and len(h) == 3, sorted(h)

    # 7. ОТКРЫТИЕ НЕДЕЛИ: задания встают на ВОСКРЕСЕНЬЯ, и только на них.
    #    Ошибка тут стоила бы 568 часов, которые не видит ни один отчёт о
    #    качестве - они лежат внутри выброшенного недельного закрытия.
    j = sunday_jobs(d(2022, 5, 13), d(2022, 6, 1))
    assert all(x[0].weekday() == 6 for x in j), j
    assert sorted({x[0] for x in j}) == [dt.date(2022, 5, 15),
                                         dt.date(2022, 5, 22),
                                         dt.date(2022, 5, 29)], j
    assert sorted({x[1] for x in j}) == list(WEEK_OPEN_UTC), j

    # 8. ЗАНЯТЫЕ ЧАСЫ ЧИТАЮТСЯ ИЗ САМОЙ ЛЕНТЫ, а не из отчёта: отчёт про
    #    эти часы молчит по построению.
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "o.parquet")
        pd.DataFrame({"time": pd.to_datetime(["2024-07-01 06:10:00",
                                               "2024-07-01 06:50:00",
                                               "2024-07-01 09:00:00"]),
                      "bid": [1.0, 1.0, 2.0],
                      "ask": [1.1, 1.1, 2.1]}).to_parquet(src, index=False)
        occ = occupied_hours(src)
        assert occ == {d(2024, 7, 1, 6), d(2024, 7, 1, 9)}, occ

    # 9. ВЫВЕРКА СУДИТ ЛЕНТУ, А НЕ ОТЧЁТ. Занятые часы известны - значит
    #    спрашивается ровно недостающий, и со сдвигом того сезона: час 10
    #    брокера 1 марта (зима, +2) это 08:00 UTC.
    occ = {d(2024, 3, 1, h) for h in range(24)} - {d(2024, 3, 1, 10)}
    j = sweep_jobs(d(2024, 3, 1), d(2024, 3, 2), occ, F.broker_offset_hours)
    assert j == [(dt.date(2024, 3, 1), 8)], j

    # 10. ПОЛНАЯ ЛЕНТА НЕ РОЖДАЕТ ЗАДАНИЙ. Иначе выверка каждый раз
    #     перекачивала бы всё окно заново.
    occ_full = {d(2024, 3, 1, h) for h in range(24)}
    assert sweep_jobs(d(2024, 3, 1), d(2024, 3, 2), occ_full,
                      F.broker_offset_hours) == []

    # 11. FAIL-CLOSED: hours still refused after the last pass are NOT signed - the helper raises; a pass that
    #     ends clean returns at once (cloud review 29.09)
    import sys as _sys
    mod, real, calls = _sys.modules[__name__], repair, []

    def stub(sym, a, b, cache, **kw):
        calls.append(1)
        return {"refused": 3 if len(calls) < 3 else 0}
    mod.repair = stub
    try:
        assert mod.repair_until_answered("X", d(2024, 3, 1), d(2024, 3, 2), "c", passes=3)["refused"] == 0
        assert len(calls) == 3
        calls.clear()
        try:
            mod.repair_until_answered("X", d(2024, 3, 1), d(2024, 3, 2), "c", passes=2)
            raise AssertionError("refused hours after the last pass must not be signed")
        except SystemExit:
            assert len(calls) == 2
        calls.clear()
        mod.repair = lambda *a, **k: {"recovered": 0, "hours_asked": 0, "hours_filled": 0}   # no gaps: no "refused" key
        assert mod.repair_until_answered("X", d(2024, 3, 1), d(2024, 3, 2), "c")["hours_asked"] == 0
    finally:
        mod.repair = real

    # 12. THE OPTIONS OF A SLOW FEED REACH THE LOADER (the E4 pipeline's sweep depends on them): --conn-timeout is this module's
    #     per-request timeout, --retries/--backoff are the loader's; a launch without them touches nothing and --sweep calls sweep
    import contextlib
    import io
    import fetch_dukascopy_ticks as F12
    saved = (mod.CONN_TIMEOUT, F12.RETRIES, F12.BACKOFF, mod.sweep)
    seen = []

    def sweep_stub(sym, a, b, cache, **kw):
        seen.append((mod.CONN_TIMEOUT, F12.RETRIES, F12.BACKOFF, kw.get("rate"), sym))
        return {"hours_asked": 7}
    mod.sweep = sweep_stub
    try:
        mod.CONN_TIMEOUT, F12.RETRIES, F12.BACKOFF = 20.0, 5, 2.0
        out12 = io.StringIO()
        with contextlib.redirect_stdout(out12):
            assert mod.main(["X", "2024-03-01", "2024-03-02", "--cache-dir", "c", "--sweep"]) == 0
            assert seen[-1] == (20.0, 5, 2.0, None, "X"), seen
            assert mod.main(["X", "2024-03-01", "2024-03-02", "--cache-dir", "c", "--sweep", "--conn-timeout", "45",
                             "--retries", "8", "--backoff", "3", "--rate", "1.5"]) == 0
            assert seen[-1] == (45.0, 8, 3.0, 1.5, "X"), seen
            # each option alone changes only itself (state of the previous call stays)
            assert mod.main(["X", "2024-03-01", "2024-03-02", "--cache-dir", "c", "--sweep", "--retries", "6"]) == 0
            assert seen[-1] == (45.0, 6, 3.0, None, "X"), seen
            assert mod.main(["X", "2024-03-01", "2024-03-02", "--cache-dir", "c", "--sweep", "--backoff", "4"]) == 0
            assert seen[-1] == (45.0, 6, 4.0, None, "X"), seen
        assert "ИТОГ X" in out12.getvalue() and "hours_asked" in out12.getvalue(), out12.getvalue()
    finally:
        mod.CONN_TIMEOUT, F12.RETRIES, F12.BACKOFF, mod.sweep = saved

    print("duka_repair_gaps: 12 самопроверок пройдено")
    return 0


def main(argv=None) -> int:
    global CONN_TIMEOUT
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol", nargs="?")
    ap.add_argument("date_from", nargs="?")
    ap.add_argument("date_to", nargs="?")
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--rate", type=float, default=None,
                    help="запросов в секунду; ниже темпа загрузки, "
                         "если рядом качается другая пара")
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--week-open", action="store_true",
                    help="добрать часы открытия недели (воскресный вечер UTC)")
    ap.add_argument("--sweep", action="store_true",
                    help="спросить КАЖДЫЙ час, которого нет в ленте")
    ap.add_argument("--conn-timeout", type=float, default=None,
                    help="секунд на один запрос (по умолчанию CONN_TIMEOUT=20); при медленном фиде хорошие ответы идут 15-33 с, и 20 с отбивает их как зависшие")
    ap.add_argument("--retries", type=int, default=None, help="попыток на час (по умолчанию как у загрузчика)")
    ap.add_argument("--backoff", type=float, default=None, help="пауза между попытками, секунд, умножается на номер попытки")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return _selftest()
    if not (a.symbol and a.date_from and a.date_to):
        ap.error("нужны symbol date_from date_to")
    cache = a.cache_dir or os.environ.get("NEVOD_TICK_CACHE_DIR")
    if not cache:
        raise SystemExit("[починка] ОТКАЗ: не задан NEVOD_TICK_CACHE_DIR.")
    if a.conn_timeout:
        CONN_TIMEOUT = a.conn_timeout
    if a.retries or a.backoff:
        import fetch_dukascopy_ticks as _F
        if a.retries:
            _F.RETRIES = a.retries
        if a.backoff:
            _F.BACKOFF = a.backoff
    fn = sweep if a.sweep else (week_open if a.week_open else repair)
    r = fn(a.symbol, dt.datetime.strptime(a.date_from, "%Y-%m-%d"),
           dt.datetime.strptime(a.date_to, "%Y-%m-%d"), cache,
           rate=a.rate, workers=a.workers)
    print()
    print("[починка] ИТОГ %s" % a.symbol)
    for k in ("hours_asked", "hours_filled", "recovered", "refused",
              "dropped_busy", "gaps_before", "gaps_after", "ticks_total"):
        if k in r:
            print("   %-14s %s" % (k, r[k]))
    if "bad_before" in r:
        print("   плохих данных %.3f%s -> %.3f%s"
              % (r["bad_before"], "%", r["bad_after"], "%"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
