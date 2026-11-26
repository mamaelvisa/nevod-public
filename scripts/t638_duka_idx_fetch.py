# -*- coding: utf-8 -*-
"""T-638: THE DUKASCOPY TICKS OF FIVE INDICES, 2013-2026, DOWNLOADED UNTIL THE CACHE IS COMPLETE.

The operator's word (chat, 02.11.2026 about 22:00, verbatim): "Загрузи тики указанных тобой индексов, и если нужно других. О месте
на диске не беспокойся, если надо грузи на ферму". The indices: US500, USTEC, US30, DE40, JP225 (T-637's five), from the open
free feed datafeed.dukascopy.com only, through scripts/fetch_dukascopy_ticks.py (month by month: fetch, verify, import, publish),
into a NEW cache D:\\Nevod_tick_cache_duka_idx - never a folder that holds the Robo or the FX tapes.

THE SPAN of each index starts at the later of 2013-01-01 and the first month in which its Dukascopy H1 bars
(D:\\Nevod_duka_bars\\bars\\<MARKET>_H1.parquet, T-577) show a traded hour (US30 and DE40: 2013-09), and ends 2026-07-31.
The feed name and the price divisor come from the MARKETS table of scripts/duka_candles_fetch.py (fetch.point_size reads it).

THE DISK RULE (CLAUDE.md, assistant's list: at least 20 GB free on D: afterwards): before every month the free space of the cache's
drive is read, and below MIN_FREE_GB the driver stops with exit code 4 - it never eats the last 20 GB.

THE CHECK (--check MARKET D0 D1): the judged mini-run. It runs the REAL path (fetch_dukascopy_ticks.run) into a scratch cache,
reads the parquet back, and compares the last tick of every UTC hour with the close of the H1 BID and ASK bars, in points; prints
ticks per hour and parquet bytes per tick. A wrong point size shows as a factor 100 (52 instead of 5200), a wrong clock as a
shifted hour.

    python -X utf8 scripts/t638_duka_idx_fetch.py --check US500 2022-05-16 2022-05-21
    python -X utf8 scripts/t638_duka_idx_fetch.py                 # all five, in order, until complete
    python -X utf8 scripts/t638_duka_idx_fetch.py --status
    python -X utf8 scripts/t638_duka_idx_fetch.py --self-test
"""
# table:ok - a download driver, no run results
from __future__ import annotations

import argparse
import datetime as dt
import glob
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import fetch_dukascopy_ticks as fetch  # noqa: E402
import duka_candles_fetch as candles  # noqa: E402

# env overrides: a second stream from the farm, whose exit address is not rate-limited with ours (T-642, 03.11)
CACHE = os.environ.get("T638_CACHE", r"<DATA>\tick_cache_duka_idx")
SCRATCH = os.environ.get("T638_SCRATCH", r"<DATA>\t638_scratch")
BARS = os.environ.get("T638_BARS", r"<DATA>\duka_bars\bars")
ORDER = ("US500", "USTEC", "US30", "DE40", "JP225")     # the operator's priority
FLOOR = dt.date(2013, 1, 1)
END = dt.date(2026, 8, 1)                               # exclusive: the last day is 2026-07-31
MIN_FREE_GB = 21.0                                      # 20 GB must stay free after the month; one month plus its TSV is well under 1 GB
PASSES = 12
PAUSE_SEC = 300.0
RETRIES = 8                                             # attempts per hourly file (as e4_duka_fetch: a slow feed needs more)
BACKOFF = 3.0
LOCK = os.path.join(ROOT, "logs", "t638_duka_idx.lock")


def say(text: str) -> None:
    print(text, flush=True)


def feed_of(market: str) -> str:
    return candles.MARKETS[market][0]


def first_traded_month(market: str, bars_dir: str = BARS) -> dt.date:
    """The first day of the first month with a traded H1 bar of the market (the bars' own `traded` flag)."""
    import pandas as pd
    d = pd.read_parquet(os.path.join(bars_dir, "%s_H1.parquet" % market), columns=["time", "traded"])
    t = pd.to_datetime(d.loc[d["traded"], "time"].min(), unit="s")
    return dt.date(t.year, t.month, 1)


def span(market: str, first=None) -> tuple:
    f = first if first is not None else first_traded_month(market)
    return max(FLOOR, f), END


def missing(market: str, cache: str = CACHE, on_disk=None, first=None) -> list:
    on_disk = on_disk or fetch.month_on_disk
    a, b = span(market, first)
    feed = feed_of(market)
    return [(x, y) for x, y in fetch.months(a, b) if not on_disk(feed, x, y, cache)]


def free_gb(path: str) -> float:
    # the drive the path itself lives on: splitdrive gives '' on Linux, so the old root-of-drive form read '/' instead of the
    # cache's own mount on the farm (08.11: '/' 26.9 GB free while /data2 had 566 GB); walk up to an existing folder instead
    p = os.path.abspath(path)
    while not os.path.exists(p) and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return shutil.disk_usage(p).free / 1e9


def foreign_tapes(cache: str) -> list:
    """Parquet files in the cache that are NOT one of the five index feeds: a folder holding the Robo or FX tapes is refused."""
    ours = {feed_of(m) for m in ORDER}
    out = []
    for p in glob.glob(os.path.join(cache, "*.parquet")):
        if os.path.basename(p).split("_")[0] not in ours:
            out.append(os.path.basename(p))
    return out


def take_lock(path: str = LOCK) -> bool:
    """One driver at a time: an O_EXCL pid file; a file of a dead pid is taken over."""
    import psutil
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for _ in range(3):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii"))
            os.close(fd)
            return True
        except FileExistsError:
            try:
                held = int(open(path, encoding="ascii").read().strip() or 0)
            except (OSError, ValueError):
                held = 0
            if held and psutil.pid_exists(held) and held != os.getpid():
                try:
                    if any(a.replace("\\", "/").endswith("t638_duka_idx_fetch.py") for a in psutil.Process(held).cmdline()):
                        return False
                except (psutil.AccessDenied, psutil.ZombieProcess):
                    return False
                except psutil.NoSuchProcess:
                    pass
            try:
                os.remove(path)
            except OSError:
                pass
    return False


def drive(markets=ORDER, run_fn=None, missing_fn=None, free_fn=None, gate=None, sleep_fn=time.sleep, passes: int = PASSES,
          pause: float = PAUSE_SEC, log=say, cache: str = CACHE) -> int:
    """Pass after pass over the markets IN ORDER, one month at a time, until no month is missing (0), the passes are spent (2)
    or the disk floor is reached (4). A month whose hours stayed refused is not published by the fetcher and is asked again
    in the next pass."""
    run_fn = run_fn or fetch.run
    missing_fn = missing_fn or (lambda m: missing(m, cache))
    free_fn = free_fn or (lambda: free_gb(cache))
    for k in range(1, passes + 1):
        left_total = 0
        for m in markets:
            todo = missing_fn(m)
            if not todo:
                continue
            log("[t638] pass %d of %d: %s (%s) %d months missing, the first %s" % (k, passes, m, feed_of(m), len(todo), todo[0][0]))
            for a, b in todo:
                if free_fn() < MIN_FREE_GB:
                    log("[t638] STOP: %.1f GB free on the cache drive, the floor is %.1f GB - the rest goes elsewhere" % (free_fn(), MIN_FREE_GB))
                    return 4
                if gate is not None and not gate(feed_of(m)):
                    return 2
                try:
                    run_fn(feed_of(m), a, b, skip_existing=True)
                except Exception as exc:                  # noqa: BLE001 - a dead month must not end the run
                    log("[t638] %s %s raised %s: %s" % (m, a, type(exc).__name__, str(exc)[:200]))
            left_total += len(missing_fn(m))
        if left_total == 0:
            log("[t638] complete: every month of %s is on disk" % ", ".join(markets))
            return 0
        if k < passes:
            log("[t638] pass %d left %d months missing - pause %.0f s" % (k, left_total, pause))
            sleep_fn(pause)
    log("[t638] %d passes spent, months still missing" % passes)
    return 2


def status_lines(cache: str = CACHE) -> list:
    out = []
    for m in ORDER:
        a, b = span(m)
        n = len(fetch.months(a, b))
        miss = missing(m, cache)
        size = sum(os.path.getsize(p) for p in glob.glob(os.path.join(cache, feed_of(m) + "_*")))
        out.append("%-6s %-14s %s..%s  %3d of %3d months on disk, %.2f GB%s" % (
            m, feed_of(m), a, b, n - len(miss), n, size / 1e9, "" if not miss else ", the first missing %s" % miss[0][0]))
    out.append("free on the cache drive: %.1f GB (floor %.1f)" % (free_gb(cache), MIN_FREE_GB))
    return out


def compare_hours(ticks_utc, bid_bars, ask_bars, point: float) -> dict:
    """Last tick of each UTC hour against the H1 close of the same hour, BID and ASK, in points.
    ticks_utc: DataFrame time (UTC, naive), bid, ask; *_bars: DataFrame time (epoch s of the hour start), close, traded."""
    import numpy as np
    import pandas as pd
    t = ticks_utc.copy()
    t["hour"] = t["time"].dt.floor("h")
    last = t.groupby("hour").last()
    per_hour = t.groupby("hour").size()
    out = {"hours_with_ticks": int(len(last)), "ticks": int(len(t)), "ticks_per_hour_median": float(per_hour.median()) if len(per_hour) else 0.0}
    for side, bars in (("bid", bid_bars), ("ask", ask_bars)):
        b = bars[bars["traded"]].copy()
        b["hour"] = pd.to_datetime(b["time"], unit="s")
        b = b[(b["hour"] >= t["hour"].min()) & (b["hour"] <= t["hour"].max())].set_index("hour")
        j = last[[side]].join(b[["close"]], how="inner")
        d = (j[side] - j["close"]).abs() / point
        out[side] = {"hours_compared": int(len(j)), "median_pts": float(d.median()) if len(d) else None,
                     "max_pts": float(d.max()) if len(d) else None, "within_2_pts": int((d <= 2.0 + 1e-6).sum()),
                     "bars_without_ticks": int(len(set(b.index) - set(last.index))),
                     "tick_hours_without_bar": int(len(set(last.index) - set(b.index))),
                     "sample": [(str(h), round(float(r[side]), 3), round(float(r["close"]), 3)) for h, r in j.head(3).iterrows()]}
        out[side]["ratio_median"] = float(np.median(j[side] / j["close"])) if len(j) else None
    return out


def to_utc(times):
    """Broker server time (as the fetcher stores it) back to UTC, hour by hour (broker_offset_hours of the UTC hour)."""
    import pandas as pd
    out = []
    for tb in pd.to_datetime(times):
        o = fetch.broker_offset_hours((tb - pd.Timedelta(hours=3)).to_pydatetime())
        u = tb - pd.Timedelta(hours=o)
        if fetch.broker_offset_hours(u.to_pydatetime()) != o:          # the switch hour: take the offset of the UTC hour itself
            o2 = fetch.broker_offset_hours(u.to_pydatetime())
            u = tb - pd.Timedelta(hours=o2)
        out.append(u)
    return pd.to_datetime(out)


def check(market: str, d0: dt.date, d1: dt.date, scratch: str = SCRATCH) -> dict:
    """The judged mini-run: the real fetch path into a scratch cache, the parquet read back and set against the H1 bars."""
    import pandas as pd
    feed = feed_of(market)
    cache = os.path.join(scratch, "%s_%s_%s" % (market, d0, d1))
    os.makedirs(cache, exist_ok=True)
    os.environ["NEVOD_TICK_CACHE_DIR"] = cache
    t0 = time.time()
    fetch.run(feed, d0, d1, skip_existing=True)
    sec = time.time() - t0
    files = [p for p in glob.glob(os.path.join(cache, feed + "_*.parquet"))]
    if not files:
        say("[t638] check %s %s..%s: NOTHING on disk" % (market, d0, d1))
        return {}
    df = pd.concat([pd.read_parquet(p) for p in files]).sort_values("time")
    nbytes = sum(os.path.getsize(p) for p in files)
    tu = df.copy()
    tu["time"] = to_utc(df["time"].values)
    point = fetch.point_size(feed)
    bid = pd.read_parquet(os.path.join(BARS, "%s_H1.parquet" % market))
    ask = pd.read_parquet(os.path.join(BARS, "%s_ASK_H1.parquet" % market))
    res = compare_hours(tu, bid, ask, point)
    res.update({"market": market, "feed": feed, "point": point, "span": "%s..%s" % (d0, d1), "seconds": round(sec, 1),
                "parquet_bytes": nbytes, "bytes_per_tick": round(nbytes / max(len(df), 1), 2),
                "bid_min": float(df["bid"].min()), "bid_max": float(df["bid"].max()),
                "spread_median_pts": float(((df["ask"] - df["bid"]) / point).median())})
    for k_, v_ in res.items():
        say("[t638] check %s: %s" % (k_, v_))
    return res


DENSITY_HOURS = (2, 8, 14, 19)            # UTC hours sampled per year: Asia, Europe, the US open, the US afternoon


def sample_day(year: int) -> dt.date:
    """The second Wednesday of May of the year - a plain trading day, no holiday in any of the five markets."""
    d = dt.date(year, 5, 1)
    d += dt.timedelta(days=(2 - d.weekday()) % 7)
    return d + dt.timedelta(days=7)


def density(market: str, years, fetch_fn=None) -> dict:
    """{year: mean ticks per sampled hour} from DENSITY_HOURS of one day per year, through the fetcher's own fetch_span
    (nothing written). The size estimate is this times the traded hours times the parquet bytes per tick of the mini-run."""
    fetch_fn = fetch_fn or fetch.fetch_span
    out = {}
    for y in years:
        d = sample_day(y)
        ticks, refused, _e = fetch_fn(feed_of(market), d, d + dt.timedelta(days=1), verbose=False,
                                      hours=[(d, h) for h in DENSITY_HOURS])
        got = len(DENSITY_HOURS) - len(refused)
        out[y] = (len(ticks) / got) if got else None
        say("[t638] density %s %s: %s ticks per hour (%d of %d hours answered)" % (market, d, None if out[y] is None else round(out[y]), got, len(DENSITY_HOURS)))
    return out


def self_test() -> int:
    import pandas as pd
    fails = []

    def ok(cond, what):
        if not cond:
            fails.append(what)
    ok(span("US500", first=dt.date(2011, 9, 1)) == (dt.date(2013, 1, 1), dt.date(2026, 8, 1)), "the span starts at the floor when the bars are older")
    ok(span("US30", first=dt.date(2013, 9, 1)) == (dt.date(2013, 9, 1), dt.date(2026, 8, 1)), "the span starts at the first traded month when it is later")
    ok([feed_of(m) for m in ORDER] == ["USA500IDXUSD", "USATECHIDXUSD", "USA30IDXUSD", "DEUIDXEUR", "JPNIDXJPY"], "the feed names come from MARKETS")
    ok(all(fetch.point_size(feed_of(m)) == 1e-3 for m in ORDER), "the point of every index feed is 1e-3 (divisor 1000)")
    ok(len(fetch.months(*span("US500", first=dt.date(2011, 9, 1)))) == 163, "163 monthly units 2013-01..2026-07")
    # the cache guard: a folder with an FX tape is foreign, one with only the five feeds is not
    import tempfile
    d = tempfile.mkdtemp(prefix="t638_")
    open(os.path.join(d, "USA500IDXUSD_2013-01-01_2013-02-01_ab.parquet"), "wb").close()
    ok(foreign_tapes(d) == [], "the five feeds are ours")
    open(os.path.join(d, "EURUSD_2013-01-01_2013-02-01_ab.parquet"), "wb").close()
    ok(foreign_tapes(d) == ["EURUSD_2013-01-01_2013-02-01_ab.parquet"], "an FX tape in the folder is found")
    # drive: order, the disk floor, a raising month, the passes
    calls, have = [], set()
    months_of = {"US500": [(dt.date(2013, 1, 1), dt.date(2013, 2, 1)), (dt.date(2013, 2, 1), dt.date(2013, 3, 1))],
                 "USTEC": [(dt.date(2013, 1, 1), dt.date(2013, 2, 1))]}

    def run_fn(feed, a, b, skip_existing):
        calls.append((feed, a))
        if (feed, a) == ("USATECHIDXUSD", dt.date(2013, 1, 1)) and len([c for c in calls if c == (feed, a)]) == 1:
            raise RuntimeError("feed down")
        have.add((feed, a))
    miss = lambda m: [(a, b) for a, b in months_of[m] if (feed_of(m), a) not in have]   # noqa: E731
    rc = drive(("US500", "USTEC"), run_fn=run_fn, missing_fn=miss, free_fn=lambda: 100.0, sleep_fn=lambda s: None, log=lambda s: None)
    ok(rc == 0 and calls == [("USA500IDXUSD", dt.date(2013, 1, 1)), ("USA500IDXUSD", dt.date(2013, 2, 1)),
                             ("USATECHIDXUSD", dt.date(2013, 1, 1)), ("USATECHIDXUSD", dt.date(2013, 1, 1))], "drive: order and the retry pass %s" % calls)
    calls.clear(); have.clear()
    rc = drive(("US500",), run_fn=run_fn, missing_fn=miss, free_fn=lambda: 20.5, sleep_fn=lambda s: None, log=lambda s: None)
    ok(rc == 4 and calls == [], "drive: below the disk floor nothing is fetched")
    rc = drive(("US500",), run_fn=lambda *a, **k: None, missing_fn=miss, free_fn=lambda: 100.0, sleep_fn=lambda s: None,
               log=lambda s: None, passes=2)
    ok(rc == 2, "drive: months that never land end with 2 after the passes")
    # compare_hours: a tick tape whose last tick per hour equals the close gives 0 points; a factor 100 is caught
    hrs = pd.date_range("2022-05-16 13:00", periods=3, freq="h")
    ticks = pd.DataFrame({"time": [h + pd.Timedelta(minutes=m) for h in hrs for m in (10, 50)],
                          "bid": [4000.0, 4001.0, 4002.0, 4003.0, 4004.0, 4005.0], "ask": [4000.5, 4001.5, 4002.5, 4003.5, 4004.5, 4005.5]})
    bars = pd.DataFrame({"time": [int(h.timestamp()) for h in hrs], "close": [4001.0, 4003.0, 4005.0], "traded": True})
    abars = bars.assign(close=bars["close"] + 0.5)
    r = compare_hours(ticks, bars, abars, 1e-3)
    ok(r["bid"]["max_pts"] == 0.0 and r["ask"]["max_pts"] == 0.0 and r["bid"]["hours_compared"] == 3 and r["ticks_per_hour_median"] == 2.0, "compare: exact %s" % r)
    r = compare_hours(ticks.assign(bid=ticks["bid"] / 100), bars, abars, 1e-3)
    ok(r["bid"]["within_2_pts"] == 0 and abs(r["bid"]["ratio_median"] - 0.01) < 1e-9, "compare: a factor 100 shows")
    # to_utc: winter +2, summer +3
    u = to_utc(pd.to_datetime(["2024-01-15 12:00", "2024-07-15 12:00"]).values)
    ok(list(u) == [pd.Timestamp("2024-01-15 10:00"), pd.Timestamp("2024-07-15 09:00")], "to_utc %s" % list(u))
    ok(sample_day(2024) == dt.date(2024, 5, 8) and sample_day(2014) == dt.date(2014, 5, 14), "the sample day is the second Wednesday of May")
    dn = density("US500", [2024], fetch_fn=lambda s, a_, b_, verbose, hours: ([(0, 1, 2)] * 12, ["%s 19h" % a_], 0))
    ok(dn == {2024: 4.0}, "density: ticks over the ANSWERED hours only %s" % dn)
    for f in fails:
        print("FAIL:", f)
    print("self-test: %s" % ("OK" if not fails else "%d FAILED" % len(fails)))
    return 0 if not fails else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", nargs=3, metavar=("MARKET", "D0", "D1"))
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--density", nargs="+", metavar="MARKET [YEARS]", help="ticks per hour sampled per year (YEARS: 2014,2025)")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--only", default="", help="comma-separated markets, in the given order (default: all five)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    fetch.RETRIES = RETRIES
    fetch.BACKOFF = BACKOFF
    if a.density:
        m = a.density[0].upper()
        years = [int(y) for y in a.density[1].split(",")] if len(a.density) > 1 else list(range(span(m)[0].year, 2027))
        density(m, years)
        return 0
    if a.check:
        m, d0, d1 = a.check
        check(m.upper(), dt.date.fromisoformat(d0), dt.date.fromisoformat(d1))
        return 0
    os.makedirs(CACHE, exist_ok=True)
    if a.status:
        say("\n".join(status_lines()))
        return 0
    bad = foreign_tapes(CACHE)
    if bad:
        say("[t638] REFUSED: %s holds tapes that are not the five index feeds (%s ...)" % (CACHE, bad[:3]))
        return 5
    os.environ["NEVOD_TICK_CACHE_DIR"] = CACHE                # over whatever the caller had
    markets = tuple(x.strip().upper() for x in a.only.split(",") if x.strip()) or ORDER
    if not take_lock():
        say("[t638] another live driver holds %s - this copy stops" % LOCK)
        return 3
    try:
        import e4_duka_fetch as e4
        say("[t638] start %s, markets %s, cache %s, free %.1f GB" % (dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ",".join(markets), CACHE, free_gb(CACHE)))
        rc = drive(markets, gate=lambda feed: e4.wait_healthy(feed, e4.probe_feed))
        say("[t638] end %s, exit %d" % (dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), rc))
        say("\n".join(status_lines()))
        return rc
    finally:
        try:
            if int(open(LOCK, encoding="ascii").read().strip() or 0) == os.getpid():
                os.remove(LOCK)
        except (OSError, ValueError):
            pass


if __name__ == "__main__":
    raise SystemExit(main())
