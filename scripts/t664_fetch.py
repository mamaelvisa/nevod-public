# -*- coding: utf-8 -*-
"""T-664 stage 2: THE DATA MAP AND THE QUEUED DOWNLOAD of the Dukascopy ticks the replica needs for the Robo non-FX CFDs.

The operator's word in the chat, 04.11.2026 22:53 (time by date), verbatim 'давай уже проверим всё' - read by the coordinator as covering
FREE Dukascopy MARKET DATA onto D: within the standing limits of CLAUDE.md (assistant's list): the open feed datafeed.dukascopy.com only, at
most 20 GB per request, at least 20 GB free on D: afterwards, nothing executable, no other source, no key or account.

--plan (cheap, nothing written to any cache): for every Robo non-FX, non-stock CFD of docs/reports/T664_census.json, the Dukascopy
  instrument of the same underlying, what is already on D: (month files with their .quality.json), the months the replica needs
  (window 1 2015-01..2022-05 needs ticks from 2015-01 - the H1 warm-up of 400 hours starts 2015-01-03; window 2 2022-06..2026-07 needs
  2022-05..2026-07), and for the missing months: the request count (the hours the fetcher asks: weekdays plus the Sunday open), the
  size from a DENSITY PROBE (4 sampled hours of one plain day per sampled year through the fetcher's own fetch_span, nothing written) x
  the traded hours per month (H1 bars where D:/Nevod_duka_bars has them, else a 24 x 5 market) x 11.5 parquet bytes per tick (measured
  on the US500 / USTEC month files, 9.5-13.1), and the hours at the measured feed rate. For a feed that is not in the MARKETS table of
  scripts/duka_candles_fetch.py the price divisor is read from the probe: the raw integer price against the Robo quote of the census
  (a power of ten). -> docs/reports/T664_data_plan.json / .txt.
--fetch (the queued download, ONE stream): waits until no T-638 index driver holds logs/t638_duka_idx.lock (that driver is the stream
  already fetching US500 / USTEC / US30 / DE40 / JP225 into D:/Nevod_tick_cache_duka_idx), then drives the t638 machinery
  (scripts/t638_duka_idx_fetch.drive: one month at a time, verify, import, publish; a refused hour keeps the month off the disk) over
  the plan's extra markets IN ORDER into a NEW cache D:/Nevod_tick_cache_duka_t664; before every month the free space is read and
  below 21 GB it stops (t638.MIN_FREE_GB), and the bytes written by this invocation are capped at 20 GB (one request).

    python -X utf8 scripts/t664_fetch.py --plan --stamp "$(date '+%Y-%m-%d %H:%M:%S %Z')"
    python -X utf8 scripts/t664_fetch.py --fetch [--no-wait] [--only XAUUSD,XAGUSD]
    python -X utf8 scripts/t664_fetch.py --self-test
"""
# table:ok - a download plan, no run results
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import json
import math
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CENSUS = os.path.join(ROOT, "docs", "reports", "T664_census.json")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T664_data_plan.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T664_data_plan.txt")
IDX_CACHE = r"<DATA>\tick_cache_duka_idx"
CACHE = r"<DATA>\tick_cache_duka_t664"
BARS = r"<DATA>\duka_bars\bars"
LOCK = os.path.join(ROOT, "logs", "t664_fetch.lock")
T638_LOCK = os.path.join(ROOT, "logs", "t638_duka_idx.lock")
BYTES_PER_TICK = 11.5
FEED_RATE = 0.44                    # requests a second, logs/duka_idx.log 2026-11-04: 548 hours of USATECHIDXUSD 2023-09 in 1250 s
CAP_GB = 20.0
W1 = (dt.date(2015, 1, 1), dt.date(2022, 6, 1))     # months of ticks for window 1 (warm-up included)
W2 = (dt.date(2022, 5, 1), dt.date(2026, 8, 1))     # months of ticks for window 2 (warm-up included), the last day 2026-07-31
#: Robo symbol -> (Dukascopy feed, market name in duka_candles_fetch.MARKETS or None, the cache it lives in, the span, note)
MAP = {
    ".US500Cash": ("USA500IDXUSD", "US500", IDX_CACHE, "both", "T-638 stream (complete)"),
    ".USTECHCash": ("USATECHIDXUSD", "USTEC", IDX_CACHE, "both", "T-638 stream (local and farm both on it)"),
    ".US30Cash": ("USA30IDXUSD", "US30", IDX_CACHE, "both", "T-638 stream, queued after USTEC"),
    ".DE40Cash": ("DEUIDXEUR", "DE40", IDX_CACHE, "both", "T-638 stream, queued after US30"),
    ".JP225Cash": ("JPNIDXJPY", "JP225", IDX_CACHE, "both", "T-638 stream, queued after DE40"),
    "XAUUSD": ("XAUUSD", "XAUUSD", CACHE, "both", "T-664 queue"),
    "XAGUSD": ("XAGUSD", None, CACHE, "both", "T-664 queue"),
    "BTCUSD": ("BTCUSD", None, CACHE, "w2", "T-664 queue; Dukascopy from 2017-05: window 2 only"),
    "ETHUSD": ("ETHUSD", None, CACHE, "w2", "T-664 queue; Dukascopy from 2017-12: window 2 only"),
    "BRENT": ("BRENTCMDUSD", "BRENT", CACHE, "both", "LAST: Robo ECN trade mode 3 (close only)"),
    "WTI": ("LIGHTCMDUSD", "WTI", CACHE, "both", "LAST: Robo ECN trade mode 3 (close only)"),
    "XAUEUR": (None, None, None, None, "no Dukascopy instrument (T578 Tickstory table); not synthesised"),
}
QUEUE = ("XAGUSD", "XAUUSD", "BTCUSD", "ETHUSD", "BRENT", "WTI")   # the T-664 queue, in order: silver first (2.8 GB fits the disk left after the indices, gold 7.4 does not)
SAMPLE_YEARS = {"both": (2015, 2018, 2021, 2024, 2026), "w2": (2022, 2024, 2026)}
DENSITY_HOURS = (2, 8, 14, 19)


def say(s: str) -> None:
    print(s, flush=True)


def months_of(span: str) -> list:
    import fetch_dukascopy_ticks as fetch
    ms = []
    for lo, hi in ((W1,) if span == "w1" else (W1, W2) if span == "both" else (W2,)):
        for m in fetch.months(lo, hi):
            if m not in ms:
                ms.append(m)
    return ms


def on_disk(feed: str, cache: str) -> set:
    """{month start} of finished month files (a .quality.json beside the parquet) of the feed in the cache."""
    out = set()
    for p in glob.glob(os.path.join(cache, "%s_*.parquet" % feed)):
        m = re.search(r"_(\d{4})-(\d{2})-01_", os.path.basename(p))
        if m and os.path.exists(p + ".quality.json"):
            out.add(dt.date(int(m.group(1)), int(m.group(2)), 1))
    return out


def feed_hours(a: dt.date, b: dt.date) -> int:
    import fetch_dukascopy_ticks as fetch
    return len(fetch._hours(a, b))


@__import__("functools").lru_cache(maxsize=None)
def traded_hours_per_month(market, year: int) -> float:
    """Traded H1 bars per month of the year from D:/Nevod_duka_bars (the bars' own 'traded' flag); a 24 x 5 market without bars."""
    if market:
        p = os.path.join(BARS, "%s_H1.parquet" % market)
        if os.path.exists(p):
            import pandas as pd
            d = pd.read_parquet(p, columns=["time", "traded"])
            y = pd.to_datetime(d["time"], unit="s").dt.year
            sel = d["traded"] & (y == min(year, int(y.max())))
            n_months = len(set(pd.to_datetime(d.loc[sel, "time"], unit="s").dt.month))
            if n_months:
                return float(sel.sum()) / n_months
    return 24.0 * 5 * 52 / 12.0


def sample_day(year: int) -> dt.date:
    """The second Wednesday of May (2026: of March, the last full spring month before the probe date)."""
    d = dt.date(year, 5 if year < 2026 else 3, 1)
    d += dt.timedelta(days=(2 - d.weekday()) % 7)
    return d + dt.timedelta(days=7)


def probe(feed: str, years, fetch_span=None) -> dict:
    """{year: (ticks per answered hour, median raw bid at the feed's point)} - nothing is written."""
    import fetch_dukascopy_ticks as fetch
    fetch_span = fetch_span or fetch.fetch_span
    out = {}
    for y in years:
        d = sample_day(y)
        ticks, refused, _e = fetch_span(feed, d, d + dt.timedelta(days=1), verbose=False, hours=[(d, h) for h in DENSITY_HOURS])
        got = len(DENSITY_HOURS) - len(refused)
        bids = sorted(t[1] for t in ticks)
        out[y] = {"per_hour": (len(ticks) / got) if got else None, "answered": got, "median_bid": bids[len(bids) // 2] if bids else None,
                  "day": d.isoformat()}
        say("[t664] probe %s %s: %s ticks per hour (%d of %d hours), median bid %s" % (feed, d, None if out[y]["per_hour"] is None else
                                                                                     round(out[y]["per_hour"]), got, len(DENSITY_HOURS), out[y]["median_bid"]))
    return out


def divisor_from(raw_bid: float, point_used: float, quote: float) -> int | None:
    """The feed's divisor: raw integer = bid / point_used; divisor = 10 ** round(log10(raw integer / quote))."""
    if not raw_bid or not quote or raw_bid <= 0 or quote <= 0:
        return None
    raw = raw_bid / point_used
    return int(10 ** round(math.log10(raw / quote)))


def estimate(per_hour_by_year: dict, months: list, traded_fn) -> float:
    """Bytes: sum over months of ticks per hour (the nearest sampled year) x traded hours per month x bytes per tick."""
    ys = sorted(y for y, v in per_hour_by_year.items() if v)
    if not ys:
        return float("nan")
    tot = 0.0
    for a, _b in months:
        y = min(ys, key=lambda q: abs(q - a.year))
        tot += per_hour_by_year[y] * traded_fn(a.year) * BYTES_PER_TICK
    return tot


def plan(stamp: str, fetch_span=None, census_path: str = CENSUS, free_gb=None) -> dict:
    import shutil
    import fetch_dukascopy_ticks as fetch
    cen = json.load(io.open(census_path, encoding="utf-8"))
    robo = {r["name"]: r for r in cen["terminals"]["robo"]["symbols"]}
    free_gb = free_gb if free_gb is not None else shutil.disk_usage("D:\\").free / 1e9
    rows = []
    for sym, (feed, market, cache, span, note) in MAP.items():
        r = {"robo": sym, "feed": feed, "market": market, "cache": cache, "span": span, "note": note,
             "robo_trade_mode": (robo.get(sym) or {}).get("trade_mode"), "robo_mid": (robo.get(sym) or {}).get("mid")}
        if not feed:
            rows.append(r)
            continue
        need = months_of(span)
        have = on_disk(feed, cache) | (on_disk(feed, IDX_CACHE) if cache != IDX_CACHE else set())
        miss = [m for m in need if m[0] not in have]
        r.update({"months_needed": len(need), "months_on_disk": len(need) - len(miss),
                  "first_missing": miss[0][0].isoformat() if miss else None, "months_missing": len(miss),
                  "requests": sum(feed_hours(a, b) for a, b in miss)})
        if miss:
            pr = probe(feed, SAMPLE_YEARS[span], fetch_span=fetch_span)
            r["probe"] = {str(k): v for k, v in pr.items()}
            if market is None:
                last = [v["median_bid"] for _y, v in sorted(pr.items()) if v["median_bid"]]
                r["divisor"] = divisor_from(last[-1] if last else None, fetch.point_size(feed), r["robo_mid"])
                r["divisor_src"] = "probe raw integer against the Robo census mid (%s)" % r["robo_mid"]
            else:
                r["divisor"] = int(1.0 / fetch.point_size(feed) + 0.5)
                r["divisor_src"] = "duka_candles_fetch.MARKETS"
            per = {y: v["per_hour"] for y, v in pr.items()}
            r["est_bytes"] = estimate(per, miss, lambda y, m=market: traded_hours_per_month(m, y))
            r["est_hours_at_feed_rate"] = r["requests"] / FEED_RATE / 3600.0
        rows.append(r)
    q = [r for r in rows if r["robo"] in QUEUE and r.get("months_missing")]
    idx = [r for r in rows if r.get("cache") == IDX_CACHE and r.get("months_missing")]
    return {"stamp": stamp, "free_gb_D": free_gb, "rows": rows, "queue": [r["robo"] for r in q],
            "queue_gb": sum(r.get("est_bytes") or 0 for r in q) / 1e9, "t638_gb": sum(r.get("est_bytes") or 0 for r in idx) / 1e9,
            "queue_requests": sum(r["requests"] for r in q), "t638_requests": sum(r["requests"] for r in idx)}


def render(P: dict) -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t664_fetch.py --plan, %s (time by date); density probe of the open feed datafeed.dukascopy.com through "
         "fetch_dukascopy_ticks.fetch_span (4 hours of one day per sampled year, nothing written); month files on D: read by name; the "
         "Robo specs from docs/reports/T664_census.json." % P["stamp"], "",
         "T-664 STAGE 2: DATA MAP - WHICH ROBO NON-FX CFDs HAVE A DUKASCOPY TICK TAPE, WHAT IS ON D:, WHAT THE REPLICA STILL NEEDS", "",
         "Needed: window 1 2015-01-20..2022-05-01 -> ticks 2015-01..2022-05; window 2 2022-06-01..2026-07-15 -> ticks 2022-05..2026-07 "
         "(the H1 warm-up of 400 hours). Size = probe ticks per hour x traded hours per month x %.1f bytes per tick (the US500 / USTEC "
         "files); hours = requests at %.2f a second (the local T-638 stream's rate today)." % (BYTES_PER_TICK, FEED_RATE), "",
         "   %-12s %-14s %-5s %5s %6s %6s %-11s %9s %7s %7s %8s  %s" % ("robo", "dukascopy", "span", "need", "on D:", "miss", "first miss",
                                                                   "requests", "est GB", "hours", "divisor", "note")]
    for r in P["rows"]:
        if not r.get("feed"):
            L.append("   %-12s %-14s %s" % (r["robo"], "-", r["note"]))
            continue
        L.append("   %-12s %-14s %-5s %5d %6d %6d %-11s %9d %7s %7s %8s  %s%s" % (
            r["robo"], r["feed"], r["span"], r["months_needed"], r["months_on_disk"], r["months_missing"], r["first_missing"] or "-",
            r["requests"], "-" if r.get("est_bytes") is None else "%.2f" % (r["est_bytes"] / 1e9),
            "-" if r.get("est_hours_at_feed_rate") is None else "%.0f" % r["est_hours_at_feed_rate"], r.get("divisor") or "-", r["note"],
            "" if r.get("robo_trade_mode") in (4, None) else " [Robo trade mode %s]" % r["robo_trade_mode"]))
    L.append("")
    L.append("Free on D: %.1f GB. The T-638 index stream still needs %.2f GB (%d requests); the T-664 queue %s needs %.2f GB (%d requests, "
             "about %.0f hours of feed at one stream). Both together leave %.1f GB free - %s the 20 GB floor." % (
                 P["free_gb_D"], P["t638_gb"], P["t638_requests"], ",".join(P["queue"]), P["queue_gb"], P["queue_requests"],
                 P["queue_requests"] / FEED_RATE / 3600.0, P["free_gb_D"] - P["t638_gb"] - P["queue_gb"],
                 "ABOVE" if P["free_gb_D"] - P["t638_gb"] - P["queue_gb"] >= 20 else "BELOW (the queue stops itself at 21 GB free)"))
    L.append("THE DOWNLOAD (--fetch): one stream, queued behind the running T-638 driver (its lock), the t638 drive() month by month into "
             "%s, free space read before every month (stop under 21 GB), at most %.0f GB per invocation; the Dukascopy price divisor of a "
             "feed outside the MARKETS table is the probe's." % (CACHE, CAP_GB))
    if P.get("decision"):
        L.append("DECISION: " + P["decision"])
    L.append("Known gap of the fetcher for crypto: fetch_dukascopy_ticks._hours asks weekdays and the Sunday open only, so a BTC / ETH tape "
             "would miss the weekend - the queue fetches them but the replica must not run them before the fetcher asks weekend hours "
             "(DEBT T-664).")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------------------ the queued fetch
def lock_alive(path: str) -> bool:
    import psutil
    try:
        pid = int(io.open(path, encoding="ascii").read().strip() or 0)
    except (OSError, ValueError):
        return False
    return bool(pid) and psutil.pid_exists(pid)


def fetch_queue(markets, wait: bool = True, plan_path: str = OUT_JSON, log=say, sleep_fn=time.sleep, drive_fn=None, free_fn=None,
                written_fn=None) -> int:
    import duka_candles_fetch as candles
    import fetch_dukascopy_ticks as fetch
    import t638_duka_idx_fetch as t638
    P = json.load(io.open(plan_path, encoding="utf-8"))
    rows = {r["robo"]: r for r in P["rows"]}
    if wait:
        while lock_alive(T638_LOCK):
            log("[t664] the T-638 index driver holds its lock - waiting 600 s (one stream)")
            sleep_fn(600)
    for m in markets:
        r = rows[m]
        if r.get("market") is None and r.get("divisor"):
            first = (2015, 1) if r["span"] == "both" else (2022, 5)
            candles.MARKETS[r["feed"]] = (r["feed"], int(r["divisor"]), first, (0.0, 1e9))   # the probe's divisor; t638 reads feed by name
        elif r.get("market") is None:
            log("[t664] %s: no divisor from the probe - skipped" % m)
            continue
    os.makedirs(CACHE, exist_ok=True)
    os.environ["NEVOD_TICK_CACHE_DIR"] = CACHE
    fetch.RETRIES, fetch.BACKOFF = t638.RETRIES, t638.BACKOFF
    t0_bytes = (written_fn or _cache_bytes)()
    key = {}
    for m in markets:
        r = rows[m]
        key[m] = r["feed"] if r.get("market") is None else r["market"]
        if r.get("market") is None:
            candles.MARKETS[key[m]] = candles.MARKETS[r["feed"]]


    def miss(mk):
        r = [x for x in rows.values() if key.get(x["robo"]) == mk][0]
        have = on_disk(r["feed"], CACHE)
        return [(a, b) for a, b in months_of(r["span"]) if a not in have]

    def free():
        used = ((written_fn or _cache_bytes)() - t0_bytes) / 1e9
        f = (free_fn or (lambda: t638.free_gb(CACHE)))()
        return f if used < CAP_GB else 0.0                       # the per-request cap reads as the floor
    return (drive_fn or t638.drive)(tuple(key[m] for m in markets if m in key), missing_fn=miss, free_fn=free, log=log, cache=CACHE)


def _cache_bytes() -> int:
    return sum(os.path.getsize(p) for p in glob.glob(os.path.join(CACHE, "*")) if os.path.isfile(p))


def self_test() -> int:
    fails = []

    def check(c, m):
        if not c:
            fails.append(m)

    check(months_of("w2")[0][0] == dt.date(2022, 5, 1) and months_of("w2")[-1][0] == dt.date(2026, 7, 1) and len(months_of("w2")) == 51,
          "window 2 needs 2022-05..2026-07, 51 months")
    check(len(months_of("both")) == 89 + 51 - 1 and months_of("both")[0][0] == dt.date(2015, 1, 1), "both windows: 2015-01..2022-05 plus 2022-05..2026-07 without a duplicate")
    check(divisor_from(52.29 * 1000 * 1e-5, 1e-5, 52.29) == 1000 and divisor_from(80000.0 * 10 * 1e-5, 1e-5, 80165.0) == 10, "divisor: XAG 1000, BTC 10")
    check(divisor_from(None, 1e-5, 1.0) is None, "no probe price, no divisor")
    check(abs(estimate({2015: 100.0, 2024: 200.0}, [(dt.date(2015, 1, 1), 0), (dt.date(2023, 1, 1), 0)], lambda y: 500.0)
              - (100 * 500 + 200 * 500) * BYTES_PER_TICK) < 1e-6, "estimate takes the nearest sampled year")
    check(sample_day(2024) == dt.date(2024, 5, 8) and sample_day(2026).month == 3, "sample day: the second Wednesday (2026 in March)")

    def fake_span(feed, d0, d1, verbose=False, hours=None):
        n = {"XAGUSD": 50}.get(feed, 10)
        return [(None, 52.0 * 1000 * 1e-5, 0)] * (n * len(hours)), [], 0
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        cp = os.path.join(td, "c.json")
        json.dump({"terminals": {"robo": {"symbols": [{"name": "XAGUSD", "trade_mode": 4, "mid": 52.29}, {"name": "BRENT", "trade_mode": 3, "mid": 94.0}]}}},
                  io.open(cp, "w", encoding="utf-8"))
        real_on_disk = globals()["on_disk"]
        globals()["on_disk"] = lambda feed, cache: set()           # hermetic: the XAG tape now sits complete on D: and would skip the probe
        try:
            P = plan("2026-11-04 23:30:00", fetch_span=fake_span, census_path=cp, free_gb=36.0)
        finally:
            globals()["on_disk"] = real_on_disk
        xag = [r for r in P["rows"] if r["robo"] == "XAGUSD"][0]
        check(xag["divisor"] == 1000 and abs(xag["probe"]["2015"]["per_hour"] - 50.0) < 1e-9 and xag["requests"] > 0, "plan: XAG divisor and density from the probe")
        check([r for r in P["rows"] if r["robo"] == "XAUEUR"][0]["feed"] is None, "XAUEUR has no feed")
        txt = render(P)
        check(txt.startswith("ПРОИСХОЖДЕНИЕ") and "close only" in txt and "weekend" in txt, "render: provenance, the close-only note, the crypto weekend gap")
        pp = os.path.join(td, "p.json")
        json.dump(P, io.open(pp, "w", encoding="utf-8"), default=str)
        seen = {}

        def drive(markets, missing_fn, free_fn, log, cache):
            seen["markets"], seen["free"] = markets, free_fn()
            return 0
        rc = fetch_queue(("XAUUSD", "XAGUSD"), wait=False, plan_path=pp, log=lambda s: None, drive_fn=drive, free_fn=lambda: 30.0, written_fn=lambda: 0)
        check(rc == 0 and seen["markets"] == ("XAUUSD", "XAGUSD") and seen["free"] == 30.0, "fetch: markets in order, the free space read")
        sizes = iter([0, int(25e9)])
        rc = fetch_queue(("XAUUSD",), wait=False, plan_path=pp, log=lambda s: None, drive_fn=drive, free_fn=lambda: 30.0, written_fn=lambda: next(sizes))
        check(seen["free"] == 0.0, "fetch: past 20 GB written in one invocation the floor is reported reached")
        waited = []
        lk = os.path.join(td, "lock")
        io.open(lk, "w", encoding="ascii").write(str(os.getpid()))
        global T638_LOCK
        old = T638_LOCK
        T638_LOCK = lk
        try:
            def sl(s):
                waited.append(s)
                os.remove(lk)
            fetch_queue(("XAUUSD",), wait=True, plan_path=pp, log=lambda s: None, drive_fn=drive, free_fn=lambda: 30.0, written_fn=lambda: 0, sleep_fn=sl)
        finally:
            T638_LOCK = old
        check(waited == [600], "fetch: waits while the T-638 driver's pid is alive")
    print("self-test: %d failures" % len(fails))
    for f in fails:
        print("  FAIL", f)
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--render", action="store_true", help="re-render the .txt from the saved plan JSON (no probe), with --decision")
    ap.add_argument("--decision", default=None)
    ap.add_argument("--no-wait", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--stamp", default=None)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        P = plan(a.stamp or dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S (python clock)"))
        json.dump(P, io.open(OUT_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        txt = render(P)
        io.open(OUT_TXT, "w", encoding="utf-8").write(txt)
        print(txt)
        return 0
    if a.render:
        P = json.load(io.open(OUT_JSON, encoding="utf-8"))
        P["queue"] = [q for q in QUEUE if q in P["queue"]]
        if a.decision:
            P["decision"] = a.decision
        json.dump(P, io.open(OUT_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        txt = render(P)
        io.open(OUT_TXT, "w", encoding="utf-8").write(txt)
        print(txt)
        return 0
    if a.fetch:
        import t638_duka_idx_fetch as t638
        if not t638.take_lock(LOCK):
            say("[t664] another T-664 fetch holds %s" % LOCK)
            return 3
        markets = tuple(x.strip() for x in a.only.split(",") if x.strip()) or QUEUE
        say("[t664] fetch start %s, markets %s" % (dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ",".join(markets)))
        rc = fetch_queue(markets, wait=not a.no_wait)
        say("[t664] fetch end %s, exit %s" % (dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), rc))
        return rc
    ap.error("one of --plan, --fetch, --self-test")


if __name__ == "__main__":
    raise SystemExit(main())
