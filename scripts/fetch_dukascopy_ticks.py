# -*- coding: utf-8 -*-
"""ЗАГРУЗКА ТИКОВ DUKASCOPY - ПОЛИГОН ХУДШЕГО СЛУЧАЯ (22.09.2026).

ЗАЧЕМ, И ЭТО МЫСЛЬ ОПЕРАТОРА. Спред у стороннего поставщика другой - значит
чужая лента НЕ заменяет нашу. Но замерено: Dukascopy шире BrokerRа в
2.3-6 раз (EURUSD 0.20 пипса против 0.20, GBPUSD 0.70 против 0.30, USDCAD
1.20 против 0.20, USDJPY 0.50 против 0.20, AUDUSD 0.90 против 0.30). Значит
она полигон ХУДШЕГО СЛУЧАЯ: конфиг, переживший её, переживёт нашего брокера
с запасом. И она отвечает на вопрос, которого проект ни разу не задал -
сколько в результате от рынка, а сколько от брокера.

ПОРЯДОК РАБОТЫ ЗАДАН ОПЕРАТОРОМ: скачали - проверили целостность - положили
в хранилище - перешли к следующей паре. Здесь это сделано на уровне МЕСЯЦА,
а не всей ленты: месяц скачивается, разбирается, проверяется и вливается,
после чего временный файл стирается. Так и диск не пухнет, и обрыв на
середине не теряет всё.

ПРЕДОХРАНИТЕЛЬ. Скрипт ОТКАЗЫВАЕТСЯ работать, если не задан
NEVOD_TICK_CACHE_DIR: чужая лента носит то же имя символа, что наша, и
попала бы поверх ленты BrokerRа, на которой измерен весь корпус.

ФОРМАТ ФИДА: почасовые .bi5 по адресу
    /datafeed/СИМВОЛ/ГГГГ/ММ/ДД/ЧЧh_ticks.bi5   (ММ нулевой: январь = 00)
сжаты LZMA, запись 20 байт big-endian: uint32 мс от начала часа, uint32 ask,
uint32 bid, float32 объём ask, float32 объём bid. Цены - целые в пунктах.
ВРЕМЯ В ФИДЕ - UTC, поэтому импорт идёт с --source-utc-offset-hours 0.

ЗАПУСК:
    python -X utf8 scripts/fetch_dukascopy_ticks.py --self-test
    set NEVOD_TICK_CACHE_DIR=...\\tick_cache_duka
    python -X utf8 scripts/fetch_dukascopy_ticks.py EURUSD 2022-06-01 2022-09-01
"""
import argparse
import datetime as dt
import http.client
import io
import lzma
import os
import shutil
import struct
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

HOST = "datafeed.dukascopy.com"
NL = chr(10)
RETRIES = 4
BACKOFF = 2.0

#: ТЕМП, И ОН ИЗ ПРАВИЛ ПОСТАВЩИКА, А НЕ ИЗ ПЕРЕБОРА. Фид ограничивает
#: примерно 5-10 запросами в секунду НА IP и отвечает 429/503 при
#: превышении. Первая версия качала в ОДИН поток без ограничителя: вышло
#: 1.3 запроса в секунду (втрое ниже разрешённого) и при этом регулярные
#: 503, каждый из которых стоил до 20 секунд отступа. Месяц EURUSD не
#: досчитался за пятнадцать минут. Правильно наоборот: держать РОВНЫЙ темп
#: чуть ниже потолка и почти не попадать в отступы.
#: Замерено 22.09.2026 на ХОЛОДНЫХ участках (первая калибровка обманула
#: сама себя: три пробы качали одни и те же часы, и следующие получили их
#: прогретыми - 0.10/с превратилось в 3.23/с не от потоков, а от чужого
#: кэша). Честная таблица:
#:     1 поток,  темп 2:  1.92 часа/с,  0 отказов
#:     4 потока, темп 5:  4.58 часа/с,  0 отказов   <- оптимум
#:     8 потоков,темп 8:  3.31 часа/с,  6 таймаутов
#:    16 потоков,темп 12: 2.44 часа/с, 18 отказов
#: Выше четырёх потоков пропускная способность ПАДАЕТ: сервер наказывает
#: за параллель таймаутами, и лишний поток стоит дороже, чем приносит.
RATE_PER_SEC = 5.0
WORKERS = 4


class _Bucket(object):
    """Простейший маркерный ведёрный ограничитель темпа, потокобезопасный."""

    def __init__(self, rate):
        import threading
        self.rate = float(rate)
        self.lock = threading.Lock()
        self.next_at = time.time()

    def take(self):
        with self.lock:
            now = time.time()
            if self.next_at < now:
                self.next_at = now
            wait = self.next_at - now
            self.next_at += 1.0 / self.rate
        if wait > 0:
            time.sleep(wait)


def _last_sunday(year, month):
    """Последнее воскресенье месяца - на нём стоит европейский перевод часов."""
    d = dt.date(year, month, 1)
    nxt = dt.date(year + (month == 12), (month % 12) + 1, 1)
    d = nxt - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)


def broker_offset_hours(when: dt.datetime) -> int:
    """Сдвиг серверного времени нашего брокера от UTC: EET с переходом.

    ЗАМЕРЕНО, А НЕ ПРЕДПОЛОЖЕНО (22.09.2026). Сравнение почасовых средних
    bid нашей ленты и ленты Dukascopy на EURUSD:
        март 2024:  лучший сдвиг +2, расхождение 0.115 пипса (без сдвига 3.434)
        июль 2024:  лучший сдвиг +3, расхождение 0.118 пипса (без сдвига 4.722)
    То есть это Восточноевропейское время с летним переводом, и ошибиться
    тут стоит трёх пипсов на каждом часе - а на них считается всё.

    Европейское правило: переход в 01:00 UTC последнего воскресенья марта
    и обратно в 01:00 UTC последнего воскресенья октября.
    """
    y = when.year
    start = dt.datetime.combine(_last_sunday(y, 3), dt.time(1, 0))
    end = dt.datetime.combine(_last_sunday(y, 10), dt.time(1, 0))
    return 3 if start <= when < end else 2


def _feed_divisors() -> dict:
    """{instrument of the feed: price divisor} for the non-currency feeds (indices, oil, gold), READ from the MARKETS table
    of scripts/duka_candles_fetch.py - the table measured on the probe of 11.10.2026 - never copied here (T-638, 02.11.2026)."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import duka_candles_fetch
    return {feed.upper(): int(div) for (feed, div, _first, _band) in duka_candles_fetch.MARKETS.values()}


def point_size(symbol: str) -> float:
    """Множитель целых цен фида. У иеновых пар три знака, у прочих пять.

    T-638 (02.11.2026): the index, oil and gold feeds (USA500IDXUSD, DEUIDXEUR, ..., XAUUSD) carry their own divisor - 1000
    for every one in the MARKETS table - and the old rule gave them 1e-5, a price 100 times too small (USA500IDXUSD at 52
    instead of 5200). A feed in that table takes 1/divisor; every other name keeps the currency rule, bit for bit."""
    s = symbol.upper()
    div = _feed_divisors().get(s)
    if div is not None:
        return 1.0 / div
    return 1e-3 if s.endswith("JPY") else 1e-5


class BadHourBody(ValueError):
    """A 200 answer whose non-empty body is not a complete LZMA stream (a dropped connection, an HTML or
    proxy page). The download treats it as a failed attempt and retries the hour."""


def decode_hour(raw: bytes, point: float, base: dt.datetime):
    """[(время, bid, ask)] из одного часового файла.

    ONLY AN EMPTY BODY IS AN EMPTY HOUR. The old `except LZMAError: data = raw` ("an empty hour arrives
    uncompressed") parsed any non-empty body that failed to decompress - a truncated stream, an HTML page -
    as 20-byte tick records, i.e. garbage prices (rv-shared-4 H1, 30.09.2026). A genuinely empty hour has
    nothing to decompress (zero bytes; the feed also answers 404 for some), so it never needed that branch.
    """
    if not raw:
        return []
    try:
        data = lzma.decompress(raw)
    except lzma.LZMAError as exc:
        raise BadHourBody("body of %d bytes is not a complete LZMA stream: %s" % (len(raw), exc)) from exc
    out = []
    # ВРЕМЯ ФИДА - UTC, А НАШ КОРПУС ЖИВЁТ В СЕРВЕРНОМ ВРЕМЕНИ БРОКЕРА.
    # Сдвиг применяется ЗДЕСЬ, при разборе, а не оставляется на потом:
    # import_csv_export его только ЗАПИСЫВАЕТ в паспорт качества, но не
    # применяет, и лента легла бы в хранилище на чужих часах.
    shift = dt.timedelta(hours=broker_offset_hours(base))
    for i in range(0, len(data) - 19, 20):
        ms, ask, bid, _av, _bv = struct.unpack(">IIIff", data[i:i + 20])
        out.append((base + shift + dt.timedelta(milliseconds=ms),
                    bid * point, ask * point))
    return out


def _get(conn, path):
    conn.request("GET", path, headers={"User-Agent": "Mozilla/5.0",
                                       "Connection": "keep-alive"})
    r = conn.getresponse()
    body = r.read()
    return r.status, body


#: ВОСКРЕСНЫЙ ВЕЧЕР UTC - ЭТО УЖЕ ПОНЕДЕЛЬНИК У БРОКЕРА, И ЕГО НАДО БРАТЬ.
#: Первая версия перебирала только будни. Неделя открывается в воскресенье
#: вечером по Гринвичу, а со сдвигом +2/+3 эти часы ложатся в понедельник
#: серверного времени - то есть терялось начало КАЖДОЙ недели. Цена ошибки
#: измерена 22.09.2026 сверкой часовых баров EURUSD с нашей лентой: 568
#: часов из 743 недостающих, по 2-3 часа каждый понедельник окна. Отчёт о
#: качестве об этом молчит по построению - detect_gaps выбрасывает недельное
#: закрытие целиком, и недостача внутри него невидима.
WEEK_OPEN_UTC = (20, 21, 22, 23)


def _hours(d_from, d_to):
    """Все часы окна, которые фид вообще может отдать: будни целиком плюс
    воскресный вечер, когда открывается неделя."""
    out, d = [], d_from
    while d < d_to:
        if d.weekday() < 5:
            out.extend((d, h) for h in range(24))
        elif d.weekday() == 6:
            out.extend((d, h) for h in WEEK_OPEN_UTC)
        d += dt.timedelta(days=1)
    return out


def fetch_span(symbol, d_from: dt.date, d_to: dt.date, verbose=True,
               rate=RATE_PER_SEC, workers=WORKERS, hours=None):
    """Тики за [d_from, d_to). Возвращает (список, отказы, пустых часов).

    Запросы идут в несколько потоков под ОБЩИМ ограничителем темпа: у
    каждого потока своё соединение, но общий ведёрный счётчик держит
    суммарную скорость ниже потолка поставщика. Так мы не попадаем в 503
    вместо того, чтобы из них выбираться.
    """
    import threading
    from concurrent.futures import ThreadPoolExecutor

    point = point_size(symbol)
    bucket = _Bucket(rate)
    local = threading.local()
    todo = _hours(d_from, d_to) if hours is None else list(hours)   # hours: a re-ask of the refused ones only (T-638)
    refused, empty_lock = [], threading.Lock()
    stats = {"empty": 0, "done": 0}

    def one(job):
        d, h = job
        path = "/datafeed/%s/%04d/%02d/%02d/%02dh_ticks.bi5" % (
            symbol, d.year, d.month - 1, d.day, h)
        for attempt in range(RETRIES):
            bucket.take()
            conn = getattr(local, "conn", None)
            if conn is None:
                conn = local.conn = http.client.HTTPSConnection(HOST, timeout=45)
            try:
                st, body = _get(conn, path)
            except Exception:                            # noqa: BLE001
                try:
                    conn.close()
                except Exception:                        # noqa: BLE001
                    pass
                local.conn = None
                time.sleep(BACKOFF * (attempt + 1))
                continue
            if st == 200:
                base = dt.datetime(d.year, d.month, d.day, h)
                try:
                    part = decode_hour(body, point, base)
                except BadHourBody:
                    time.sleep(BACKOFF * (attempt + 1))      # a broken body is a failed attempt: retry
                    continue
                with empty_lock:
                    stats["done"] += 1
                    if not part:
                        stats["empty"] += 1
                return part
            if st == 404:
                with empty_lock:
                    stats["done"] += 1
                    stats["empty"] += 1
                return []
            time.sleep(BACKOFF * (attempt + 1))          # 429/503
        with empty_lock:
            refused.append("%s %02dh" % (d, h))
        return []

    ticks = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for i, part in enumerate(ex.map(one, todo), 1):
            ticks.extend(part)
            if verbose and i % 120 == 0:
                el = time.time() - t0
                print("[duka] %s: часов %d/%d, тиков %d, %.1f зап/с"
                      % (symbol, i, len(todo), len(ticks), i / max(el, 1e-9)),
                      flush=True)
    ticks.sort(key=lambda x: x[0])
    return ticks, refused, stats["empty"]


def _n(v):
    """Сколько дыр: поле приходит то списком, то числом - оба вида живые."""
    if v is None:
        return 0
    if isinstance(v, int):
        return v
    try:
        return len(v)
    except TypeError:
        return 0


def write_mt5_tsv(ticks, path):
    """Тот формат, который умеет читать tick_cache.parse_mt5_csv_export."""
    with io.open(path, "w", encoding="ascii", newline=NL) as f:
        f.write("<DATE>\t<TIME>\t<BID>\t<ASK>\t<LAST>\t<VOLUME>\t<FLAGS>" + NL)
        for t, bid, ask in ticks:
            f.write("%s\t%s\t%.5f\t%.5f\t\t\t%s"
                    % (t.strftime("%Y.%m.%d"),
                       t.strftime("%H:%M:%S.") + "%03d" % (t.microsecond // 1000),
                       bid, ask, NL))
    return path


def months(d_from: dt.date, d_to: dt.date):
    """[(начало, конец)] помесячно - единица скачивания и проверки."""
    out, a = [], dt.date(d_from.year, d_from.month, 1)
    if a < d_from:
        a = d_from
    while a < d_to:
        ny, nm = (a.year + 1, 1) if a.month == 12 else (a.year, a.month + 1)
        b = min(dt.date(ny, nm, 1), d_to)
        out.append((a, b))
        a = b
    return out


def _month_path(symbol, a, b, cache) -> str:
    """The cache path of a month AS THE IMPORT WRITES IT: import_csv_export clamps date_to to the start of today, so the
    current month's file carries today's date, not the month end (cloud review of the fixes, 29.09, 3.2: month_on_disk looked
    for the unclamped name and re-downloaded the current month on every resume, one file per day)."""
    from python_bridge import tick_cache
    return tick_cache._cache_path(symbol, dt.datetime(a.year, a.month, a.day),
                                  tick_cache._clamp_future(dt.datetime(b.year, b.month, b.day)), cache)


def month_on_disk(symbol, a, b, cache) -> bool:
    """The month's file is already in the cache AND is a whole parquet - a resumed download skips it (29.09: an app
    restart would have started four 3.5-year ranges from their first month again, throwing hours of fetched months
    away). Whole means: not empty and the parquet footer reads with rows in it. A file that only EXISTS is not enough
    (cloud review 29.09): a process killed mid-write leaves a 0-byte or truncated file under the final name, and the
    resume used to take it for a finished month for good."""
    path = _month_path(symbol, a, b, cache)
    try:
        if os.path.getsize(path) <= 0:
            return False
        import pyarrow.parquet as pq
        return pq.ParquetFile(path).metadata.num_rows > 0
    except Exception:                                    # noqa: BLE001 - missing, empty, truncated: not on disk
        return False


def _replace_retry(src: str, dst: str, tries: int = 6, sleep=time.sleep) -> None:
    """os.replace with the bounded retry tick_cache's own _write_quality has: on Windows a target another process holds open
    (an antivirus scan, a backtest reading the month) raises PermissionError (WinError 5) for a moment (cloud review of the
    fixes, 29.09, 3.4). The last failure is raised - loudly, with the stage left where it is."""
    for k in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if k == tries - 1:
                raise
            sleep(0.2 * (2 ** k))


def staged_final_name(stage: str, fallback: str) -> str:
    """The parquet an import really wrote into its stage: the one file that is neither a quality report nor an mmap sidecar.
    It carries the CLAMPED end date for the current month; the name computed beforehand may not match (3.2)."""
    mains = [n for n in os.listdir(stage) if n.endswith(".parquet")]
    return mains[0] if len(mains) == 1 else fallback


def _publish_stage(stage: str, cache: str, final_name: str, sleep=time.sleep) -> None:
    """Move a finished import from its stage directory into the cache: the sidecars first, the parquet LAST, each by
    os.replace (atomic on one volume). tick_cache writes straight to the final name, so an import done in the cache
    itself and killed half-way left a truncated parquet that month_on_disk once took for a finished month."""
    names = sorted(os.listdir(stage), key=lambda n: (n == final_name, n))
    for n in names:
        _replace_retry(os.path.join(stage, n), os.path.join(cache, n), sleep=sleep)
    os.rmdir(stage)


REASK_ROUNDS = 3          # rounds of re-asking the refused hours of a month before the month is left for the next pass
REASK_PAUSE = 60.0        # seconds between rounds: a 503/429 storm of the feed passes in about a minute


def _refused_job(s: str):
    """(date, hour) back from a refused-hour label "YYYY-MM-DD HHh" written by fetch_span."""
    d, h = s.split()
    return dt.date.fromisoformat(d), int(h.rstrip("h"))


def reask_refused(symbol, a, b, ticks, refused, empty, rounds=None, pause=None, fetch=None, sleep=time.sleep):
    """Ask the refused hours of [a, b) again, up to `rounds` times with a pause; their ticks join the month. Returns
    (ticks sorted, still refused, empty hours). 503/429/timeouts do not mean 'no data' (memory: a refused hour is not empty)."""
    rounds = REASK_ROUNDS if rounds is None else rounds
    pause = REASK_PAUSE if pause is None else pause
    fetch = fetch_span if fetch is None else fetch
    for k in range(rounds):
        if not refused:
            break
        print("[duka] %s %s: переспрашиваю %d часов с отказом (круг %d из %d)" % (symbol, a, len(refused), k + 1, rounds),
              flush=True)
        sleep(pause)
        more, refused, e2 = fetch(symbol, a, b, verbose=False, hours=[_refused_job(r) for r in refused])
        ticks = list(ticks) + list(more)
        empty += e2
    ticks.sort(key=lambda x: x[0])
    return ticks, refused, empty


def run(symbol, d_from, d_to, keep_tsv=False, skip_existing=False):
    cache = os.environ.get("NEVOD_TICK_CACHE_DIR")
    if not cache:
        raise SystemExit(
            "[duka] ОТКАЗ: не задан NEVOD_TICK_CACHE_DIR. Чужая лента носит "
            "то же имя символа, что наша, и легла бы поверх ленты "
            "BrokerRа, на которой измерен весь корпус. Задайте отдельный "
            "каталог, например tick_cache_duka.")
    os.makedirs(cache, exist_ok=True)
    from python_bridge import tick_cache

    total, bad = 0, []
    for a, b in months(d_from, d_to):
        if skip_existing and month_on_disk(symbol, a, b, cache):
            print("[duka] %s %s: уже на диске - пропускаю" % (symbol, a), flush=True)
            continue
        bad_file = _month_path(symbol, a, b, cache)
        # exists but NOT whole (a killed write): out it goes, then re-fetch. A WHOLE file is never removed before the fetch
        # (cloud review of the fixes, 29.09: without --skip-existing the old code deleted a good month first, and a failed
        # fetch then lost it)
        if os.path.exists(bad_file) and not month_on_disk(symbol, a, b, cache):
            print("[duka] %s %s: файл в кэше НЕ целый - убираю и качаю заново" % (symbol, a), flush=True)
            tick_cache._remove_cache_entry(bad_file)
        t0 = time.time()
        ticks, refused, empty = fetch_span(symbol, a, b, verbose=True)
        ticks, refused, empty = reask_refused(symbol, a, b, ticks, refused, empty)
        if refused:
            # A REFUSED HOUR IS NOT AN EMPTY HOUR (T-638, 02.11.2026): a month still missing hours after the re-asks is
            # NOT imported - it stays off the disk, so the next --skip-existing pass fetches it again instead of keeping a
            # silent hole for good. The old code imported such a month with its holes.
            print("[duka] %s %s: часов с отказом после переспросов %d (%s) - месяц НЕ кладу, будет перекачан"
                  % (symbol, a, len(refused), ", ".join(refused[:5])), flush=True)
            bad.append("%s: отказов %d, не положен" % (a, len(refused)))
            continue
        if not ticks:
            print("[duka] %s %s: НИ ОДНОГО ТИКА - месяц пропущен" % (symbol, a),
                  flush=True)
            bad.append(str(a))
            continue
        tsv = os.path.join(cache, "_incoming_%s_%s.tsv" % (symbol, a))
        write_mt5_tsv(ticks, tsv)
        stage = os.path.join(cache, "_stage_%s_%s_%d" % (symbol, a, os.getpid()))   # per PROCESS: two fetchers of one month must not share it
        shutil.rmtree(stage, ignore_errors=True)         # a leftover of a killed import of THIS month
        os.makedirs(stage)
        res = tick_cache.import_csv_export(
            symbol, tsv, dt.datetime(a.year, a.month, a.day),
            dt.datetime(b.year, b.month, b.day),
            # сдвиг уже применён при разборе, поэтому для импорта лента
            # приходит в серверном времени брокера - как и наши
            source_utc_offset_hours=float(broker_offset_hours(
                dt.datetime(a.year, a.month, a.day))),
            cache_dir=stage)
        _publish_stage(stage, cache, staged_final_name(stage, os.path.basename(bad_file)))
        if not keep_tsv:
            try:
                os.remove(tsv)
            except Exception:                            # noqa: BLE001
                pass
        total += len(ticks)
        print("[duka] %s %s..%s: тиков %8d, за %5.0f с, отказов часов %3d, "
              "пустых %3d, дыр в кэше %s, плохих данных %.2f%s"
              % (symbol, a, b, len(ticks), time.time() - t0, len(refused),
                 empty, _n(res.get("gaps")),
                 res.get("bad_data_percent") or 0.0, "%"), flush=True)
        if refused:
            bad.append("%s: отказов %d" % (a, len(refused)))
    print("[duka] ИТОГО %s: тиков %d%s"
          % (symbol, total, ("; ПРОБЛЕМЫ: " + "; ".join(bad)) if bad else ""))
    return total, bad


def self_test() -> int:
    # 00. ВОЗОБНОВЛЕНИЕ: месяц, чей файл уже в кэше, находится; соседний - нет
    import tempfile
    from python_bridge import tick_cache as _tc
    _d = tempfile.mkdtemp(prefix="duka_resume_")
    import pandas as _pd
    _p = _tc._cache_path("NZDUSD", dt.datetime(2009, 3, 1), dt.datetime(2009, 4, 1), _d)
    _pd.DataFrame({"time": _pd.to_datetime(["2009-03-02 10:00:00"]), "bid": [0.5], "ask": [0.51]}).to_parquet(_p)
    assert month_on_disk("NZDUSD", dt.date(2009, 3, 1), dt.date(2009, 4, 1), _d)
    assert not month_on_disk("NZDUSD", dt.date(2009, 4, 1), dt.date(2009, 5, 1), _d)
    # cloud review 29.09: a file that merely EXISTS is not a finished month - empty, truncated, foreign bytes
    _p2 = _tc._cache_path("NZDUSD", dt.datetime(2009, 5, 1), dt.datetime(2009, 6, 1), _d)
    open(_p2, "wb").close()
    assert os.path.exists(_p2) and not month_on_disk("NZDUSD", dt.date(2009, 5, 1), dt.date(2009, 6, 1), _d)
    raw = open(_p, "rb").read()
    open(_p2, "wb").write(raw[: len(raw) // 2])
    assert not month_on_disk("NZDUSD", dt.date(2009, 5, 1), dt.date(2009, 6, 1), _d)
    open(_p2, "wb").write(b"x")
    assert not month_on_disk("NZDUSD", dt.date(2009, 5, 1), dt.date(2009, 6, 1), _d)
    # the stage publish: sidecars first, the parquet last, the stage directory gone
    _st = os.path.join(_d, "_stage_t")
    os.makedirs(_st)
    for _n in ("a.parquet.time.npy", "a.parquet.quality.json", "a.parquet"):
        open(os.path.join(_st, _n), "wb").write(b"1")
    _publish_stage(_st, _d, "a.parquet")
    assert not os.path.exists(_st) and all(os.path.exists(os.path.join(_d, _n)) for _n in
                                          ("a.parquet.time.npy", "a.parquet.quality.json", "a.parquet"))
    # cloud review of the fixes (29.09). 3.2: the CURRENT month's path carries today's date (the import's clamp), a past month's is unchanged
    today = dt.date.today()
    cur_a = dt.date(today.year, today.month, 1)
    cur_b = dt.date(today.year + (today.month == 12), today.month % 12 + 1, 1)
    assert str(today) in os.path.basename(_month_path("EURUSD", cur_a, cur_b, _d)), _month_path("EURUSD", cur_a, cur_b, _d)
    assert "2009-04-01" in os.path.basename(_month_path("NZDUSD", dt.date(2009, 3, 1), dt.date(2009, 4, 1), _d))
    # 3.2: the final name is what the stage holds (a name computed beforehand may carry the unclamped end)
    _st2 = os.path.join(_d, "_stage_u")
    os.makedirs(_st2)
    for _n in ("E_2026-09-01_2026-09-29_ab.parquet.time.npy", "E_2026-09-01_2026-09-29_ab.parquet.quality.json",
               "E_2026-09-01_2026-09-29_ab.parquet"):
        open(os.path.join(_st2, _n), "wb").write(b"1")
    assert staged_final_name(_st2, "E_2026-09-01_2026-10-01_zz.parquet") == "E_2026-09-01_2026-09-29_ab.parquet"
    _st3 = os.path.join(_d, "_stage_empty")
    os.makedirs(_st3)
    assert staged_final_name(_st3, "fallback.parquet") == "fallback.parquet"             # nothing staged: the computed name stands
    _publish_stage(_st2, _d, staged_final_name(_st2, "x"))
    assert os.path.exists(os.path.join(_d, "E_2026-09-01_2026-09-29_ab.parquet")), "the parquet must land under its own name"
    # 3.4: a busy target is retried a bounded number of times, then the last error is raised
    _calls = []

    def _flaky(src, dst):
        _calls.append(1)
        if len(_calls) < 3:
            raise PermissionError("WinError 5")
    _real_replace = os.replace
    os.replace = _flaky
    try:
        _replace_retry("a", "b", tries=6, sleep=lambda s: None)
        assert len(_calls) == 3, _calls
        _calls.clear()

        def _always(src, dst):
            _calls.append(1)
            raise PermissionError("WinError 5")
        os.replace = _always
        try:
            _replace_retry("a", "b", tries=4, sleep=lambda s: None)
            raise AssertionError("a target that stays busy must raise after the last try")
        except PermissionError:
            assert len(_calls) == 4, _calls
    finally:
        os.replace = _real_replace
    # 4.2: the fetcher's own parser finds the symbol and the dates wherever the flags stand
    _ns = build_parser().parse_known_args(["--skip-existing", "EURCAD", "2008-01-01", "2011-08-01"])[0]
    assert (_ns.symbol, _ns.date_from, _ns.date_to, _ns.skip_existing) == ("EURCAD", "2008-01-01", "2011-08-01", True)
    # 0. ЧАСЫ ЗАПРОСА: будни целиком, воскресный вечер - только открытие
    #    недели, суббота - никогда. Ошибка здесь невидима для отчётов о
    #    качестве и стоила 568 часов на EURUSD (22.09.2026).
    hh = _hours(dt.date(2022, 5, 13), dt.date(2022, 5, 24))
    days = {}
    for d_, h_ in hh:
        days.setdefault(d_.weekday(), set()).add(h_)
    assert 5 not in days, sorted(days)                  # суббота не спрашивается
    assert days[6] == set(WEEK_OPEN_UTC), sorted(days[6])
    assert days[0] == set(range(24)), sorted(days[0])

    # 1. МНОЖИТЕЛЬ ЦЕНЫ: у иеновых пар три знака, у прочих пять
    assert point_size("EURUSD") == 1e-5
    assert point_size("usdjpy") == 1e-3
    assert point_size("CHFJPY") == 1e-3
    # 1a. T-638: the index/oil/gold feeds take 1/divisor of the MARKETS table (1000 each), the currencies are untouched
    for _fx in ("EURUSD", "AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD", "USDCHF"):
        assert point_size(_fx) == 1e-5, _fx
    for _fx in ("USDJPY", "EURJPY", "GBPJPY"):
        assert point_size(_fx) == 1e-3, _fx
    for _feed in ("USA500IDXUSD", "USATECHIDXUSD", "USA30IDXUSD", "DEUIDXEUR", "JPNIDXJPY", "BRENTCMDUSD",
                  "LIGHTCMDUSD", "XAUUSD", "usa500idxusd"):
        assert point_size(_feed) == 1e-3, (_feed, point_size(_feed))
    import duka_candles_fetch as _dcf
    assert {f.upper() for (f, _d, _s, _b) in _dcf.MARKETS.values()} == set(_feed_divisors()), "every MARKETS feed is known"
    # a raw tick of USA500IDXUSD decodes to an index level inside the table's own plausible band (a 100x error would not)
    _lo, _hi = _dcf.MARKETS["US500"][3]
    _rec = lzma.compress(struct.pack(">IIIff", 0, 5223170, 5222670, 1.0, 1.0), format=lzma.FORMAT_ALONE)
    _t = decode_hour(_rec, point_size("USA500IDXUSD"), dt.datetime(2024, 5, 14, 14))[0]
    assert _lo < _t[1] < _hi and abs(_t[1] - 5222.67) < 1e-9 and abs(_t[2] - 5223.17) < 1e-9, _t
    # 1c. T-638: refused hours are asked again and only the hours named; a month refused to the end stays refused
    assert _refused_job("%s %02dh" % (dt.date(2024, 5, 14), 7)) == (dt.date(2024, 5, 14), 7)
    _asked = []

    def _fake(sym, a_, b_, verbose=False, hours=None):
        _asked.append(list(hours))
        got_ = [(dt.datetime(d_.year, d_.month, d_.day, h_), 1.0, 1.1) for d_, h_ in hours if h_ != 9]
        return got_, ["%s %02dh" % (d_, h_) for d_, h_ in hours if h_ == 9 and len(_asked) < 2], 0
    _base = [(dt.datetime(2024, 5, 14, 12), 1.0, 1.1)]
    _tk, _rf, _em = reask_refused("X", dt.date(2024, 5, 1), dt.date(2024, 6, 1), _base,
                                  ["2024-05-14 07h", "2024-05-14 09h"], 3, rounds=3, pause=0, fetch=_fake, sleep=lambda s: None)
    assert _asked == [[(dt.date(2024, 5, 14), 7), (dt.date(2024, 5, 14), 9)], [(dt.date(2024, 5, 14), 9)]], _asked
    assert _rf == [] and _em == 3 and [t_[0].hour for t_ in _tk] == [7, 12], (_rf, _tk)
    _asked.clear()
    _tk, _rf, _em = reask_refused("X", dt.date(2024, 5, 1), dt.date(2024, 6, 1), [], ["2024-05-14 09h"], 0, rounds=1,
                                  pause=0, fetch=lambda *a_, **k_: ([], ["2024-05-14 09h"], 0), sleep=lambda s: None)
    assert _rf == ["2024-05-14 09h"], "a month refused to the end must stay refused, not become empty"
    # fetch_span asks ONLY the hours it is given (no network: the connection and the GET are stand-ins)
    global _get
    _paths, _real_get, _real_conn = [], _get, http.client.HTTPSConnection

    def _fake_get(conn, path):
        _paths.append(path)
        return (503, b"") if path.endswith("09h_ticks.bi5") else (404, b"")
    _get, http.client.HTTPSConnection = _fake_get, (lambda *a_, **k_: object())
    _old_backoff = BACKOFF
    try:
        globals()["BACKOFF"] = 0.0
        _tk, _rf, _em = fetch_span("X", dt.date(2024, 5, 14), dt.date(2024, 5, 15), verbose=False, rate=1000.0,
                                   hours=[(dt.date(2024, 5, 14), 7), (dt.date(2024, 5, 14), 9)])
    finally:
        _get, http.client.HTTPSConnection = _real_get, _real_conn
        globals()["BACKOFF"] = _old_backoff
    assert sorted(set(_paths)) == ["/datafeed/X/2024/04/14/07h_ticks.bi5", "/datafeed/X/2024/04/14/09h_ticks.bi5"], _paths
    assert _rf == ["2024-05-14 09h"] and _em == 1 and _tk == [], (_rf, _em)

    # 1b. ЧАСЫ БРОКЕРА: зима +2, лето +3, и дни ПЕРЕХОДА названы поимённо.
    #     Ошибка тут стоит трёх пипсов на каждом часе.
    assert _last_sunday(2024, 3) == dt.date(2024, 3, 31), _last_sunday(2024, 3)
    assert _last_sunday(2024, 10) == dt.date(2024, 10, 27)
    assert broker_offset_hours(dt.datetime(2024, 3, 5, 10)) == 2
    assert broker_offset_hours(dt.datetime(2024, 7, 15, 10)) == 3
    assert broker_offset_hours(dt.datetime(2024, 3, 31, 0, 59)) == 2
    assert broker_offset_hours(dt.datetime(2024, 3, 31, 1, 0)) == 3
    assert broker_offset_hours(dt.datetime(2024, 10, 27, 0, 59)) == 3
    assert broker_offset_hours(dt.datetime(2024, 10, 27, 1, 0)) == 2
    assert broker_offset_hours(dt.datetime(2026, 1, 5, 12)) == 2

    # 2. РАЗБОР ЗАПИСИ: 20 байт big-endian, цены целые в пунктах, и время
    #    УЖЕ сдвинуто в часы брокера.
    base = dt.datetime(2024, 3, 5, 10)
    # the wire form is an LZMA stream (the old fixture fed the raw record, which only worked through the
    # "non-LZMA body is parsed as ticks" fallback that rv-shared-4 H1 removed)
    rec = lzma.compress(struct.pack(">IIIff", 1500, 108513, 108512, 1.0, 2.0), format=lzma.FORMAT_ALONE)
    got = decode_hour(rec, 1e-5, base)
    assert len(got) == 1, got
    t, bid, ask = got[0]
    assert t == base + dt.timedelta(hours=2, milliseconds=1500), t
    summer = decode_hour(rec, 1e-5, dt.datetime(2024, 7, 15, 10))
    assert summer[0][0] == dt.datetime(2024, 7, 15, 13, 0, 1, 500000), summer[0][0]
    assert abs(bid - 1.08512) < 1e-9 and abs(ask - 1.08513) < 1e-9
    assert ask > bid, "ask обязан быть выше bid, иначе перепутан порядок полей"

    # 3. ПУСТОЙ ЧАС НЕ ПАДАЕТ И НЕ ВЫДУМЫВАЕТ ТИКОВ
    assert decode_hour(b"", 1e-5, base) == []
    # ... but a NON-EMPTY body that is not a whole LZMA stream is an error, never ticks
    try:
        decode_hour(b"<html>busy</html>", 1e-5, base)
        raise AssertionError("an HTML body was parsed as ticks")
    except BadHourBody:
        pass

    # 4. МЕСЯЦЫ РЕЖУТСЯ ВСТЫК, БЕЗ ДЫР И БЕЗ НАХЛЁСТА
    ms = months(dt.date(2022, 6, 15), dt.date(2022, 9, 1))
    assert ms[0] == (dt.date(2022, 6, 15), dt.date(2022, 7, 1)), ms[0]
    assert ms[-1] == (dt.date(2022, 8, 1), dt.date(2022, 9, 1)), ms[-1]
    for (a1, b1), (a2, _) in zip(ms, ms[1:]):
        assert b1 == a2, (b1, a2)

    # 5. TSV ЧИТАЕТСЯ ТЕМ ЖЕ РАЗБОРЩИКОМ, ЧТО И ВЫГРУЗКА MT5 - иначе импорт
    #    молча получит ноль строк
    import tempfile
    from python_bridge import tick_cache as tc
    ticks = [(base + dt.timedelta(milliseconds=i * 250), 1.08512 + i * 1e-5,
              1.08513 + i * 1e-5) for i in range(5)]
    p = os.path.join(tempfile.mkdtemp(), "probe.tsv")
    write_mt5_tsv(ticks, p)
    df = tc.parse_mt5_csv_export(p)
    assert len(df) == 5, len(df)
    assert list(df.columns) == ["time", "bid", "ask"], list(df.columns)
    assert abs(float(df["ask"].iloc[0]) - 1.08513) < 1e-9
    assert (df["ask"].values > df["bid"].values).all()

    # 6. ПРЕДОХРАНИТЕЛЬ: без каталога чужого мира работа НЕВОЗМОЖНА
    old = os.environ.pop("NEVOD_TICK_CACHE_DIR", None)
    try:
        raised = False
        try:
            run("EURUSD", dt.date(2024, 1, 1), dt.date(2024, 1, 2))
        except SystemExit:
            raised = True
        assert raised, "загрузчик обязан отказаться писать в общий кэш"
    finally:
        if old is not None:
            os.environ["NEVOD_TICK_CACHE_DIR"] = old

    print("self-test: OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """The fetcher's command line, in ONE place: the anchors supervisor identifies a running fetcher with this very parser
    instead of guessing positions (cloud review of the fixes, 29.09, 4.2: a flag before the symbol hid the process)."""
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol", nargs="?")
    ap.add_argument("date_from", nargs="?")
    ap.add_argument("date_to", nargs="?")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--keep-tsv", action="store_true")
    ap.add_argument("--skip-existing", action="store_true", help="resume: months already in the cache are skipped")
    return ap


def main() -> int:
    ap = build_parser()
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not (a.symbol and a.date_from and a.date_to):
        ap.error("нужны СИМВОЛ ДАТА_ОТ ДАТА_ДО")
    run(a.symbol.upper(), dt.date.fromisoformat(a.date_from),
        dt.date.fromisoformat(a.date_to), keep_tsv=a.keep_tsv, skip_existing=a.skip_existing)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
