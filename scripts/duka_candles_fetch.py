# -*- coding: utf-8 -*-
"""T-577: THE HOURLY CANDLE FILES OF DUKASCOPY FOR OIL, THE INDICES AND GOLD (the operator's word, chat, 11.10.2026 about 08:52: "... качай").

WHAT. One file per instrument and MONTH from the open datafeed, BID side, hourly candles:
    /datafeed/<INSTRUMENT>/<YYYY>/<MM>/BID_candles_hour_1.bi5          (MM is ZERO-based: January = 00)
compressed with LZMA, a record of 24 bytes big-endian: uint32 seconds from the start of the month (UTC), uint32 open, uint32 close, uint32 low, uint32 high (integers: price x divisor),
float32 volume.  The divisor is 1000 for every instrument here (read off the levels of the first probe, 11.10.2026: BRENT 62178 = 62.178 in March 2015, DAX 11380504 = 11380.5, S&P 500 2106593 = 2106.6) and is
CHECKED again by a plausible band per instrument.  The file holds EVERY hour of the month, the closed ones too: a closed hour is a FILLER (volume 0 and a flat bar at the last price), so a bar counts as
TRADED unless it is a filler; counting the bars of a day without that distinction would count 24 for every day.

WHY THE RULES BELOW (each was read off the probe of 11.10.2026, not assumed).
* A 503 does NOT mean "no such month": the feed answered 503 "No server is available" for a nonexistent instrument AND for DAX in an ordinary month.  Only an answer 200 with a whole file is an answer; 429,
  5xx, a timeout and a reset are REFUSALS - the key stays missing and is asked again in the next pass.  Nothing is ever recorded as empty from a refusal.
* A 404 is the one "there is no such file" the feed gives (DAX before its history, a month in the future), but it is not taken on one word either: a call that gets 404 at least twice and nothing better counts ONE
  confirmation in absent.json, and a month with ABSENT_CONFIRM confirmations from separate passes is final ("absent").  A live server that says 404 is alive: it does not count towards a streak of refusals.
* A month BEFORE the history of an instrument is not refused and not empty: the feed answers 200 with a PLACEHOLDER file (gold, January 2001: 744 records, all fillers, price 1250).  And the history of the candles
  begins EARLIER than the tick table says (light crude oil traded in December 2012, the table says 2013-01-01).  So the first month is found from the data: after the declared first month the scan goes BACK until
  BOUNDARY_STOP months in a row before the earliest traded month are placeholders.
* The raw body is kept as downloaded (a few KB a month) in raw/<INSTRUMENT>/<YYYY>-<MM>.bi5 and everything else is derived from it: the decoder can change, the download is not repeated.  A body is written only when
  it decodes (whole LZMA stream, whole records, offsets on the hour and increasing inside the month, the OHLC order sane); a file that decodes but breaks the layout goes to suspect/ and the run ends with code 3.
* The cache is the only truth: what is missing is what is not in raw/.  The run is RESUMABLE and may be killed at any moment; a second copy is refused by a lock.

The data is for T-577 (the second class of strategies, stage 1 on the long history of the non-currency markets).  It does not touch the tick caches: another directory, D:\\Nevod_duka_bars.

THE ASK SIDE (the operator's word, 11.10 about 10:44, "качаем"): the same files with ASK_candles_hour_1.bi5, only for the months in which the BID side has traded hours, to measure the spread of the non-currency markets (the closing ASK minus the
closing BID of the same traded hour).  The storage name of the ASK side is the instrument plus "_ASK" (raw/<INSTRUMENT>_ASK/, the absent store, bars/<MARKET>_ASK_H1.parquet), so the two sides never mix and nothing else changes.

    python -X utf8 scripts/duka_candles_fetch.py --side ASK                      # all markets, the months of the BID side, until complete
    python -X utf8 scripts/duka_candles_fetch.py --side ASK --status | --build
    python -X utf8 scripts/duka_candles_fetch.py --spreads                       # docs/reports/T577_duka_spreads.txt from the two parquet sides

    python -X utf8 scripts/duka_candles_fetch.py                                   # all markets, until complete
    python -X utf8 scripts/duka_candles_fetch.py --markets BRENT --from 2015-01 --end 2015-03 --no-boundary     # a slice
    python -X utf8 scripts/duka_candles_fetch.py --status | --build | --report | --verify-fx EURUSD 2020-03
    python -X utf8 scripts/duka_candles_fetch.py --self-test
"""
# table:ok - a download tool, no run results
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import io
import json
import lzma
import os
import random
import re
import struct
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

HOST = "datafeed.dukascopy.com"
CACHE = r"<DATA>\duka_bars"
LOCK = os.path.join(ROOT, "logs", "duka_candles_fetch.lock")
REPORT = os.path.join(ROOT, "docs", "reports", "T577_duka_bars.txt")
REC = struct.Struct(">IIIIIf")          # offset seconds, open, close, low, high, volume
#: market (the project's name) -> (instrument of the feed, price divisor, declared first month of the tick table, plausible band of a traded price).
#: The band is not a filter: it catches a wrong divisor (a factor 10 off lands outside every band here).
MARKETS = {
    "BRENT": ("BRENTCMDUSD", 1000, (2011, 9), (5.0, 200.0)),
    "WTI": ("LIGHTCMDUSD", 1000, (2013, 1), (-50.0, 200.0)),           # the front future printed negative in April 2020; an unsigned field cannot carry it
    "DE40": ("DEUIDXEUR", 1000, (2011, 9), (3000.0, 25000.0)),
    "JP225": ("JPNIDXJPY", 1000, (2011, 9), (6000.0, 45000.0)),
    "US30": ("USA30IDXUSD", 1000, (2011, 9), (8000.0, 40000.0)),
    "US500": ("USA500IDXUSD", 1000, (2011, 9), (900.0, 6000.0)),
    "USTEC": ("USATECHIDXUSD", 1000, (2011, 9), (1500.0, 20000.0)),
    "XAUUSD": ("XAUUSD", 1000, (2003, 5), (200.0, 3000.0)),
}
#: the decoder check: currencies have bars built from OUR Dukascopy ticks, so the candle file of one month can be compared with them bar by bar.
VALIDATION = {"EURUSD": ("EURUSD", 100000, (2020, 3), (0.5, 2.0))}
END = (2022, 6)                         # the seam: the Robo history takes over after it
FLOOR = (2000, 1)                       # the backward scan never goes before this
BOUNDARY_STOP = 3                       # placeholder (or absent) months in a row before the earliest traded month that end the backward scan
ABSENT_CONFIRM = 2                      # calls (in separate passes) that must end in 404 before a month is final as "absent"
WORKERS = 4
RATE_PER_SEC = 2.0                      # a ceiling only: the feed gave 7-29 s an answer on 11.10, four workers make about 0.3 a second
TIMEOUT = 60.0
RETRIES = 4                             # attempts per key per pass
BACKOFF = 3.0
PASSES = 12
PASS_PAUSE = 180.0
ABORT_AFTER = 12                        # this many refusals in a row end a pass early: the feed is down, asking on only burns minutes
RAW_RE = re.compile(r"^(\d{4})-(\d{2})\.bi5$")
ASK_SUFFIX = "_ASK"                     # storage name of the ASK side = the instrument of the feed plus this
SPREADS_REPORT = os.path.join(ROOT, "docs", "reports", "T577_duka_spreads.txt")
#: the costs the stage-1 sieve ACCEPTED (scripts/t577_sieve.py: a full trade, basis points); the report sets the measured medians beside them
ACCEPTED_BP = {"DE40": 1.5, "US500": 1.5, "XAUUSD": 2.0, "BRENT": 6.0}
ZERO_YEAR = 0.5                         # a year in which at least this share of the hours has ASK equal to BID carries no information about the spread (the earliest years of some series)
BAD_SHARE = 0.05                        # more than this share of traded bars with an impossible OHLC order = the layout is not what this reader assumes


def say(text: str) -> None:
    """The log line, flushed: a detached run writes to a file and a block-buffered print shows nothing for an hour (found 11.10 at the first launch)."""
    print(text, flush=True)


class BadBody(ValueError):
    """A 200 answer that is not a whole LZMA stream of whole records (a dropped connection, an HTML page).  A failed attempt: ask again."""


class BadLayout(ValueError):
    """A file that decodes but breaks the layout this reader assumes.  Not retried: it is kept in suspect/ for a human."""


def mi(y: int, m: int) -> int:
    return y * 12 + (m - 1)


def ym(i: int) -> tuple:
    return i // 12, i % 12 + 1


def month_range(a: tuple, b: tuple) -> list:
    """[(year, month)] from a to b INCLUSIVE."""
    return [ym(i) for i in range(mi(*a), mi(*b) + 1)]


def days_in(y: int, m: int) -> int:
    ny, nm = ym(mi(y, m) + 1)
    return (dt.date(ny, nm, 1) - dt.date(y, m, 1)).days


def month_start(y: int, m: int) -> int:
    return int(dt.datetime(y, m, 1, tzinfo=dt.timezone.utc).timestamp())


def split_feed(name: str) -> tuple:
    """(instrument of the feed, side) of a storage name: the ASK side is the instrument plus ASK_SUFFIX, every other name is the BID side."""
    if name.endswith(ASK_SUFFIX):
        return name[:-len(ASK_SUFFIX)], "ASK"
    return name, "BID"


def feed_path(feed: str, y: int, m: int) -> str:
    inst, side = split_feed(feed)
    return "/datafeed/%s/%04d/%02d/%s_candles_hour_1.bi5" % (inst, y, m - 1, side)


def raw_path(feed: str, y: int, m: int, cache: str = CACHE) -> str:
    return os.path.join(cache, "raw", feed, "%04d-%02d.bi5" % (y, m))


def is_filler(o, h, l, c, v) -> bool:
    """A closed hour: no volume and a flat bar."""
    return v == 0 and o == h and h == l and l == c


def decode_month(body: bytes, divisor: int, y: int, m: int) -> list:
    """[(epoch UTC, open, high, low, close, volume)] of one monthly file, the fields of the record put in the usual order (the file holds open, close, low, high)."""
    if not body:
        raise BadBody("empty body")
    try:
        data = lzma.decompress(body)
    except (lzma.LZMAError, EOFError) as exc:
        raise BadBody("body of %d bytes is not a whole LZMA stream: %s" % (len(body), exc)) from exc
    if not data or len(data) % REC.size:
        raise BadBody("%d bytes is not a whole number of %d-byte records" % (len(data), REC.size))
    start, limit, prev = month_start(y, m), days_in(y, m) * 86400, -1
    out, traded, viol = [], 0, 0
    for off, o, c, l, h, v in REC.iter_unpack(data):
        if off % 3600 or off >= limit or off <= prev:
            raise BadLayout("record offset %d is not an increasing whole hour inside %04d-%02d" % (off, y, m))
        prev = off
        bar = (start + off, o / divisor, h / divisor, l / divisor, c / divisor, v)
        out.append(bar)
        if not is_filler(bar[1], bar[2], bar[3], bar[4], v):
            traded += 1
            if bar[3] > min(bar[1], bar[4]) or bar[2] < max(bar[1], bar[4]):
                viol += 1
    if traded and viol > BAD_SHARE * traded:
        raise BadLayout("%d of %d traded bars of %04d-%02d break the open/close/low/high order" % (viol, traded, y, m))
    return out


def month_facts(bars: list) -> dict:
    """What one decoded month holds: records, traded bars (not fillers), the first and last traded hour, bars that break the OHLC order, bars with a price of zero, the lowest low and the highest high."""
    tr = [b for b in bars if not is_filler(b[1], b[2], b[3], b[4], b[5])]
    return {
        "records": len(bars), "traded": len(tr), "absent": False,
        "first": tr[0][0] if tr else None, "last": tr[-1][0] if tr else None,
        "viol": sum(1 for b in tr if b[3] > min(b[1], b[4]) or b[2] < max(b[1], b[4])),
        "zeros": sum(1 for b in tr if 0 in (b[1], b[2], b[3], b[4])),
        "lo": min(b[3] for b in tr) if tr else None, "hi": max(b[2] for b in tr) if tr else None,
    }


def write_atomic(path: str, body: bytes) -> None:
    """The file appears whole or not at all: a killed process leaves a .tmp, never a half file under the final name."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(body)
    os.replace(tmp, path)


_ABSENT_LOCK = threading.Lock()
#: the facts of a month the feed has no file for (confirmed 404): nothing in it, and it says so
ABSENT_FACTS = {"records": 0, "traded": 0, "absent": True, "first": None, "last": None, "viol": 0, "zeros": 0, "lo": None, "hi": None}


def absent_path(cache: str = CACHE) -> str:
    return os.path.join(cache, "absent.json")


def load_absent(cache: str = CACHE) -> dict:
    """{'<INSTRUMENT>/<YYYY>-<MM>': {'n': confirmations, 'last': time}}; a missing or damaged file is an empty store (the months are simply asked again)."""
    try:
        with open(absent_path(cache), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def note_gone(cache: str, feed: str, y: int, m: int, now: dt.datetime | None = None) -> int:
    """One more call in which the server said 404 at least twice and nothing better; the new count of the month."""
    key = "%s/%04d-%02d" % (feed, y, m)
    with _ABSENT_LOCK:
        d = load_absent(cache)
        e = d.get(key)
        n = (int(e.get("n", 0)) if isinstance(e, dict) else 0) + 1
        d[key] = {"n": n, "last": (now or dt.datetime.now()).strftime("%Y-%m-%d %H:%M:%S")}
        os.makedirs(cache, exist_ok=True)
        tmp = absent_path(cache) + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, indent=1, sort_keys=True)
        os.replace(tmp, absent_path(cache))
    return n


def confirmed_absent(feed: str, cache: str = CACHE) -> set:
    """{(y, m)} of the months of an instrument with ABSENT_CONFIRM confirmations of a 404."""
    out = set()
    for key, e in load_absent(cache).items():
        name, _, ymm = key.partition("/")
        if name == feed and isinstance(e, dict) and int(e.get("n", 0)) >= ABSENT_CONFIRM:
            y, mo = ymm.split("-")
            out.add((int(y), int(mo)))
    return out


def on_disk(feed: str, divisor: int, cache: str = CACHE) -> tuple:
    """({(y, m): facts} of the raw files that decode and of the months confirmed absent, [(y, m)] of the files that do not decode).  The cache is the only truth; a raw file wins over an absent mark."""
    d = os.path.join(cache, "raw", feed)
    out, bad = {}, []
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        mm = RAW_RE.match(name)
        if not mm:
            continue
        y, mo = int(mm.group(1)), int(mm.group(2))
        try:
            with open(os.path.join(d, name), "rb") as f:
                out[(y, mo)] = month_facts(decode_month(f.read(), divisor, y, mo))
        except (OSError, ValueError):
            bad.append((y, mo))
    for k in confirmed_absent(feed, cache):
        if k not in out and k not in bad:
            out[k] = dict(ABSENT_FACTS)
    return out, bad


def plan(first: tuple, disk: dict, end: tuple = END, boundary: bool = True, floor: tuple = FLOOR, only=None) -> list:
    """The months still to ask for, one instrument: the main range first..end that is not on disk (and, when `only` is a set, is in it: the ASK side asks for the months the BID side has), and (boundary=True) the next
    BOUNDARY_STOP months before the earliest traded month that are not on disk, until BOUNDARY_STOP months in a row before it are placeholders.  The boundary needs the answers of the earlier pass, so the scan walks back
    BOUNDARY_STOP months at a time."""
    todo = [k for k in month_range(first, end) if k not in disk and (only is None or k in only)]
    if boundary:
        traded = [k for k, f in disk.items() if f["traded"]]
        anchor = min(traded) if traded else first
        run, k = 0, mi(*anchor) - 1
        while run < BOUNDARY_STOP and k >= mi(*floor):
            if ym(k) not in disk and ym(k) not in todo:
                todo.append(ym(k))
            run += 1
            k -= 1
    return sorted(todo)


def fetch_month(feed: str, divisor: int, y: int, m: int, cache: str, get_fn, sleep=time.sleep, retries: int = RETRIES, backoff: float = BACKOFF, take=lambda: None) -> tuple:
    """Ask for one month.  ('ok', facts) after the raw body was written; ('gone', n) when the server said 404 at least twice and nothing better (n = the confirmations of the month so far, see ABSENT_CONFIRM);
    ('refused', why) when no attempt gave a whole file; ('suspect', why) for a file that decodes but breaks the layout (kept in suspect/)."""
    path, why = feed_path(feed, y, m), "no attempt"
    n404, last = 0, None
    for attempt in range(retries):
        take()
        last = None
        try:
            status, body = get_fn(path)
        except Exception as exc:                                # noqa: BLE001 - a reset, a timeout, a refused connection are all one answer: not now
            why = type(exc).__name__
            sleep(backoff * (attempt + 1))
            continue
        if status == 200:
            try:
                bars = decode_month(body, divisor, y, m)
            except BadBody as exc:
                why = "bad body: %s" % exc
                sleep(backoff * (attempt + 1))
                continue
            except BadLayout as exc:
                write_atomic(os.path.join(cache, "suspect", feed, "%04d-%02d.bi5" % (y, m)), body)
                return "suspect", str(exc)
            write_atomic(raw_path(feed, y, m, cache), body)
            return "ok", month_facts(bars)
        last = status
        n404 += status == 404
        why = "http %s" % status                                # 429, 5xx: not an answer about the data; 404: an answer, but taken only on repetition
        sleep(backoff * (attempt + 1))
    if last == 404 and n404 >= 2:
        return "gone", note_gone(cache, feed, y, m)
    return "refused", why


def make_get(host: str = HOST, timeout: float = TIMEOUT):
    """A get(path) -> (status, body) with one connection per thread, dropped after any error."""
    local = threading.local()

    def get(path):
        conn = getattr(local, "conn", None)
        if conn is None:
            conn = local.conn = http.client.HTTPSConnection(host, timeout=timeout)
        try:
            conn.request("GET", path, headers={"User-Agent": "Mozilla/5.0", "Connection": "keep-alive"})
            r = conn.getresponse()
            return r.status, r.read()
        except Exception:                                       # noqa: BLE001
            try:
                conn.close()
            except Exception:                                   # noqa: BLE001
                pass
            local.conn = None
            raise
    return get


class Streak:
    """Refusals in a row across the workers of one pass; a success resets it.  At ABORT_AFTER the pass stops asking."""

    def __init__(self, limit: int = ABORT_AFTER):
        self.limit, self.n, self.lock = limit, 0, threading.Lock()

    def note(self, ok: bool) -> None:
        with self.lock:
            self.n = 0 if ok else self.n + 1

    def tripped(self) -> bool:
        with self.lock:
            return self.n >= self.limit


def run_pass(todo: list, cache: str, get_fn, workers: int = WORKERS, bucket=None, sleep=time.sleep, retries: int = RETRIES, backoff: float = BACKOFF, streak: "Streak | None" = None, log=say) -> dict:
    """One pass over the keys (market, feed, divisor, year, month).  {'ok': n, 'refused': [..], 'gone': [..], 'suspect': [..], 'skipped': n}.  A 404 is an answer of a live server: it never counts towards the streak of refusals."""
    from concurrent.futures import ThreadPoolExecutor
    streak = streak or Streak()
    res = {"ok": 0, "refused": [], "gone": [], "suspect": [], "skipped": 0}
    lock = threading.Lock()
    t0 = time.time()

    def one(key):
        mk, feed, div, y, m = key
        if streak.tripped():
            with lock:
                res["skipped"] += 1
            return
        st, info = fetch_month(feed, div, y, m, cache, get_fn, sleep=sleep, retries=retries, backoff=backoff, take=(bucket.take if bucket else (lambda: None)))
        streak.note(st != "refused")
        with lock:
            if st == "ok":
                res["ok"] += 1
                done = res["ok"]
                if done % 25 == 0:
                    log("[candles] %d of %d in this pass, %.0f s" % (done, len(todo), time.time() - t0))
            elif st == "suspect":
                res["suspect"].append((mk, y, m, info))
                log("[candles] SUSPECT %s %04d-%02d: %s" % (mk, y, m, info))
            elif st == "gone":
                res["gone"].append((mk, y, m, info))
            else:
                res["refused"].append((mk, y, m, info))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(one, todo))
    return res


def keys_to_ask(markets: dict, cache: str, end: tuple, first_override, boundary: bool, only=None) -> list:
    """The keys (market, feed, divisor, year, month) still to ask for.  `only` ({market: set of months}) limits the main range per market; a market that is not in it has nothing to ask.
    Without an explicit first month (a slice) the range of a market that has months in `only` starts at the earliest of them when that is before the table's first month: the BID side found such months by its
    backward scan, and the ASK side must not stop at the table (11.10: 24 months of BRENT and WTI were never asked while the run printed 'nothing is left to ask')."""
    out = []
    for mk, (feed, div, first, _band) in markets.items():
        disk, _bad = on_disk(feed, div, cache)
        mine = only.get(mk, set()) if only is not None else None
        start = first_override or (min(first, min(mine)) if mine else first)
        for (y, m) in plan(start, disk, end, boundary, only=mine):
            out.append((mk, feed, div, y, m))
    return out


def run(markets: dict, cache: str = CACHE, end: tuple = END, first_override=None, boundary: bool = True, passes: int = PASSES, pause: float = PASS_PAUSE, get_fn=None, workers: int = WORKERS,
        rate: float = RATE_PER_SEC, sleep=time.sleep, retries: int = RETRIES, backoff: float = BACKOFF, log=say, shuffle: bool = True, only=None) -> int:
    """Passes until nothing is missing: 0 complete, 2 still missing when the passes are spent, 3 when a suspect file was kept (checked first: it needs a human).
    The order of a pass is shuffled (seeded by the pass number): a run of months that the feed refuses for a reason of their own, side by side in the list, would otherwise trip the streak of refusals at the
    start of every pass and the markets behind them would never be asked (found on the first launch, 11.10: DAX before its history gives 404 and held the pass up)."""
    get_fn = get_fn or make_get()
    import fetch_dukascopy_ticks as fetch
    bucket = fetch._Bucket(rate)
    suspects = []
    for k in range(1, passes + 1):
        skip = {(x[0], x[1], x[2]) for x in suspects}                # a file that broke the layout is not asked again: it waits for a human
        todo = [t for t in keys_to_ask(markets, cache, end, first_override, boundary, only) if (t[0], t[3], t[4]) not in skip]
        if not todo:
            log("[candles] nothing is left to ask")
            return 3 if suspects else 0
        if shuffle:
            random.Random(k).shuffle(todo)
        log("[candles] pass %d of %d: %d months to ask, the first %s %04d-%02d" % (k, passes, len(todo), todo[0][0], todo[0][3], todo[0][4]))
        res = run_pass(todo, cache, get_fn, workers=workers, bucket=bucket, sleep=sleep, retries=retries, backoff=backoff, log=log)
        suspects += res["suspect"]
        log("[candles] pass %d: %d ok, %d refused, %d said 404 (final after %d), %d suspect, %d skipped after a streak of refusals"
            % (k, res["ok"], len(res["refused"]), len(res["gone"]), ABSENT_CONFIRM, len(res["suspect"]), res["skipped"]))
        for mk, y, m, why in res["refused"][:5]:
            log("[candles]   refused %s %04d-%02d: %s" % (mk, y, m, why))
        # A pause is for what needs TIME: a feed that refuses (a streak that stopped the pass is refusals too), or a 404 whose second confirmation must come from another pass.  New months of the backward scan need none.
        if k < passes and (res["refused"] or any(g[3] < ABSENT_CONFIRM for g in res["gone"])):
            sleep(pause)
    left = keys_to_ask(markets, cache, end, first_override, boundary, only)
    log("[candles] %d passes spent, %d months still missing, the first %s" % (passes, len(left), "%s %04d-%02d" % (left[0][0], left[0][3], left[0][4]) if left else "-"))
    return 3 if suspects else (2 if left else 0)


def pid_alive(pid: int) -> bool:
    try:
        import psutil
        return psutil.pid_exists(pid) and "duka_candles_fetch" in " ".join(psutil.Process(pid).cmdline())
    except Exception:                                           # noqa: BLE001 - a process that cannot be read counts as alive: a second fetcher spends the feed's allowance twice
        return True


def acquire(path: str = LOCK, pid: int | None = None, alive=pid_alive) -> bool:
    """The lock file is CREATED exclusively; a holder that is gone is replaced.  False when a live holder has it."""
    pid = os.getpid() if pid is None else pid
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w") as f:
                f.write(str(pid))
            return True
        except FileExistsError:
            try:
                with open(path) as f:
                    holder = int(f.read().strip() or 0)
            except (OSError, ValueError):
                holder = 0
            if holder and alive(holder):
                return False
            try:
                os.remove(path)
            except OSError:
                return False
    return False


def release(path: str = LOCK, pid: int | None = None) -> None:
    pid = os.getpid() if pid is None else pid
    try:
        with open(path) as f:
            if int(f.read().strip() or 0) != pid:
                return
        os.remove(path)
    except (OSError, ValueError):
        pass


def market_facts(mk: str, spec: tuple, cache: str, end: tuple = END, expected=None) -> dict:
    """One line of truth about a market from the raw files and the absent marks: months on disk against the main range (or against `expected`, the months the BID side has, for the ASK side), the first and last traded
    month, placeholders and absent months before the first, holes after it (a month with no traded hour, of either kind), the band check."""
    feed, div, first, band = spec
    disk, bad = on_disk(feed, div, cache)
    traded = sorted(k for k, f in disk.items() if f["traded"])
    f0, f1 = (traded[0] if traded else None), (traded[-1] if traded else None)
    rng = month_range(first, end) if expected is None else sorted(expected)
    holes = [k for k in disk if f0 and k > f0 and not disk[k]["traded"]]
    lo = min((f["lo"] for f in disk.values() if f["traded"]), default=None)
    hi = max((f["hi"] for f in disk.values() if f["traded"]), default=None)
    return {
        "market": mk, "feed": feed, "divisor": div, "declared_first": first, "range_months": len(rng), "range_on_disk": sum(1 for k in rng if k in disk), "on_disk": len(disk),
        "first_traded": f0, "last_traded": f1, "placeholders_before": sum(1 for k in disk if f0 and k < f0 and not disk[k]["traded"] and not disk[k]["absent"]),
        "absent_before": sum(1 for k in disk if f0 and k < f0 and disk[k]["absent"]), "holes": sorted(holes), "absent_holes": sorted(k for k in holes if disk[k]["absent"]),
        "traded_bars": sum(f["traded"] for f in disk.values()), "viol": sum(f["viol"] for f in disk.values()), "zeros": sum(f["zeros"] for f in disk.values()),
        "lo": lo, "hi": hi, "band": band, "out_of_band": bool(traded) and (lo < band[0] or hi > band[1]), "bad_files": sorted(bad),
        "missing": [k for k in rng if k not in disk],
    }


def fmt_month(k) -> str:
    return "-" if k is None else "%04d-%02d" % k


def status_lines(markets: dict, cache: str = CACHE, end: tuple = END, expected=None) -> list:
    out = []
    for mk, spec in markets.items():
        f = market_facts(mk, spec, cache, end, None if expected is None else expected.get(mk, set()))
        out.append("%-7s %-14s %3d of %3d months of the range on disk, traded %s .. %s, placeholders before %d, absent before %d, holes %d (absent %d), bars %d, band %s%s%s"
                   % (mk, f["feed"], f["range_on_disk"], f["range_months"], fmt_month(f["first_traded"]), fmt_month(f["last_traded"]), f["placeholders_before"], f["absent_before"], len(f["holes"]),
                      len(f["absent_holes"]), f["traded_bars"], "OUT" if f["out_of_band"] else "ok", ", bad files %d" % len(f["bad_files"]) if f["bad_files"] else "",
                      ", missing %d" % len(f["missing"]) if f["missing"] else ""))
    return out


def raw_digest(feed: str, cache: str) -> str:
    """One sha256 over the sorted (file name, sha256 of the body) of an instrument: the provenance of whatever is built from it."""
    d, h = os.path.join(cache, "raw", feed), hashlib.sha256()
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if RAW_RE.match(name):
            with open(os.path.join(d, name), "rb") as f:
                h.update(name.encode("ascii") + hashlib.sha256(f.read()).digest())
    return h.hexdigest()


def build(mk: str, spec: tuple, cache: str = CACHE, now: dt.datetime | None = None) -> dict:
    """Decode the raw files of a market into bars/<MARKET>_H1.parquet (time = UTC epoch seconds; open, high, low, close, volume; traded = not a filler) and bars/<MARKET>_H1.meta.json."""
    import pandas as pd
    feed, div, first, band = spec
    disk, bad = on_disk(feed, div, cache)
    rows = []
    for (y, m) in sorted(disk):
        if disk[(y, m)]["absent"]:
            continue                                            # the feed has no file for it: there is nothing to decode
        with open(raw_path(feed, y, m, cache), "rb") as f:
            rows.extend(decode_month(f.read(), div, y, m))
    df = pd.DataFrame(rows, columns=["time", "open", "high", "low", "close", "volume"])
    df["traded"] = ~((df["volume"] == 0) & (df["open"] == df["high"]) & (df["high"] == df["low"]) & (df["low"] == df["close"]))
    df = df.astype({"time": "int64", "volume": "float64", "traded": "bool"})
    os.makedirs(os.path.join(cache, "bars"), exist_ok=True)
    pq_path = os.path.join(cache, "bars", "%s_H1.parquet" % mk)
    tmp = pq_path + ".tmp"
    df.to_parquet(tmp, index=False)
    os.replace(tmp, pq_path)
    tr = df[df["traded"]]
    meta = {
        "market": mk, "feed": feed, "side": split_feed(feed)[1], "divisor": div, "time": "UTC epoch seconds of the start of the hour", "traded": "not a filler (a filler: volume 0 and a flat bar)",
        "source": "https://%s%s (month zero-based)" % (HOST, feed_path(feed, 2000, 1).replace("2000/00", "<YYYY>/<MM-1>")),
        "months": sum(1 for f in disk.values() if not f["absent"]), "absent_months": [list(k) for k in sorted(k for k, f in disk.items() if f["absent"])],
        "rows": int(len(df)), "traded_rows": int(len(tr)), "first_traded_utc": int(tr["time"].iloc[0]) if len(tr) else None, "last_traded_utc": int(tr["time"].iloc[-1]) if len(tr) else None,
        "raw_sha256": raw_digest(feed, cache), "bad_files": [list(k) for k in bad], "built_at": (now or dt.datetime.now()).strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(os.path.join(cache, "bars", "%s_H1.meta.json" % mk), "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, indent=1, ensure_ascii=True)
    return meta


def compare_bars(candles: list, rates: dict, offset_fn, tol: float = 1.5e-5) -> dict:
    """The traded candle bars (epoch UTC, o, h, l, c, v) against bars built from ticks, {server epoch: (o, h, l, c)}, the server hour being the UTC hour plus the broker offset of that moment."""
    n = miss = ok = 0
    worst = 0.0
    missing_at = []
    for (t, o, h, l, c, v) in candles:
        if is_filler(o, h, l, c, v):
            continue
        n += 1
        shift = offset_fn(dt.datetime.fromtimestamp(t, dt.timezone.utc).replace(tzinfo=None)) * 3600
        r = rates.get(t + shift)
        if r is None:
            miss += 1
            missing_at.append(t)
            continue
        d = max(abs(o - r[0]), abs(h - r[1]), abs(l - r[2]), abs(c - r[3]))
        worst = max(worst, d)
        if d <= tol:
            ok += 1
    return {"traded": n, "missing": miss, "matched": ok, "max_diff": worst, "missing_at": missing_at[:12]}


def verify_fx(sym: str, y: int, m: int, cache: str, get_fn=None) -> dict:
    """Download (if not yet on disk) the candle month of a currency and compare it with the bars built from our Dukascopy ticks."""
    import fetch_dukascopy_ticks as fetch
    import pandas as pd
    import t577_sieve as S
    feed, div, _first, _band = VALIDATION[sym]
    if (y, m) not in on_disk(feed, div, cache)[0]:
        st, info = fetch_month(feed, div, y, m, cache, get_fn or make_get())
        if st != "ok":
            return {"error": "download %s: %s" % (st, info)}
    with open(raw_path(feed, y, m, cache), "rb") as f:
        candles = decode_month(f.read(), div, y, m)
    lo, hi = month_start(y, m) + 3 * 3600, month_start(*ym(mi(y, m) + 1)) + 3 * 3600
    path = next((p for d0, d1, p in S.scan_rates(S.DUKA).get(sym, []) if d0 <= "%04d-%02d-15" % (y, m) and d1 >= "%04d-%02d-15" % ym(mi(y, m) + 1)), None)
    if path is None:
        return {"error": "no rates file of %s covers %04d-%02d" % (sym, y, m)}
    df = pd.read_parquet(path)
    df = df[(df["time"] >= lo - 6 * 3600) & (df["time"] <= hi + 6 * 3600)]
    rates = {int(t): (o, h, l, c) for t, o, h, l, c in zip(df["time"], df["open"], df["high"], df["low"], df["close"])}
    out = compare_bars(candles, rates, fetch.broker_offset_hours)
    out["rates_file"] = os.path.basename(path)
    out["missing_at"] = [dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC") for t in out["missing_at"]]
    return out


def render_report(markets: dict, cache: str, now: dt.datetime, end: tuple = END) -> str:
    L = ["T-577: ЧАСОВЫЕ СВЕЧИ DUKASCOPY ДЛЯ НЕФТИ, ИНДЕКСОВ И ЗОЛОТА (scripts/duka_candles_fetch.py --report, %s)" % now.strftime("%d.%m.%Y %H:%M"),
         "ПРОИСХОЖДЕНИЕ: https://%s/datafeed/<инструмент>/<ГГГГ>/<ММ-1>/BID_candles_hour_1.bi5, сторона BID, месячные файлы, сырьё в %s\\raw, числа читаются с диска заново" % (HOST, cache), ""]
    L.append("%-7s %-14s %7s %-9s %-9s %-9s %-9s %-7s %-9s %-7s %-6s %s" % ("рынок", "инструмент", "месяцев", "первый", "последний", "заглушек", "нет файла", "дыр", "часов", "OHLC", "нули", "диапазон цен (допуск)"))
    for mk, spec in markets.items():
        f = market_facts(mk, spec, cache, end)
        L.append("%-7s %-14s %3d/%-3d %-9s %-9s %-9d %-9d %-7d %-9d %-7d %-6d %s .. %s (%s .. %s)%s"
                 % (mk, f["feed"], f["range_on_disk"], f["range_months"], fmt_month(f["first_traded"]), fmt_month(f["last_traded"]), f["placeholders_before"], f["absent_before"], len(f["holes"]), f["traded_bars"], f["viol"], f["zeros"],
                    "-" if f["lo"] is None else "%g" % f["lo"], "-" if f["hi"] is None else "%g" % f["hi"], f["band"][0], f["band"][1], "  ВНЕ ДОПУСКА" if f["out_of_band"] else ""))
        if f["holes"]:
            L.append("        дыры (месяц без торгового часа после первого торгового; нет файла у фида: %d): %s" % (len(f["absent_holes"]), ", ".join(fmt_month(k) for k in f["holes"][:24])))
        if f["missing"]:
            L.append("        НЕ СКАЧАНО (%d): %s" % (len(f["missing"]), ", ".join(fmt_month(k) for k in f["missing"][:24])))
        if f["bad_files"]:
            L.append("        НЕ РАЗБИРАЮТСЯ файлы: %s" % ", ".join(fmt_month(k) for k in f["bad_files"][:24]))
    L += ["", "Заглушка - месяц без единого торгового часа (все записи плоские с нулевым объёмом): фид отдаёт его вместо отказа до начала истории инструмента.",
          "Нет файла - месяц, на который фид ответил 404 в %d отдельных проходах (отказ 503 и таймаут сюда не относятся и месяцем 'нет' не считаются)." % ABSENT_CONFIRM,
          "Торговым считается час, который не заглушка (объём 0 и плоский бар). Дыра - месяц без торгового часа ПОСЛЕ первого торгового."]
    return "\n".join(L) + "\n"


def ask_markets(markets: dict) -> dict:
    """The ASK side of every market: the same table with the storage name of the ASK side."""
    return {mk: (feed + ASK_SUFFIX, div, first, band) for mk, (feed, div, first, band) in markets.items()}


def bid_months(spec: tuple, cache: str = CACHE) -> set:
    """The months in which the BID side of a market has traded hours (the months the ASK side asks for)."""
    feed, div, _first, _band = spec
    return {k for k, f in on_disk(feed, div, cache)[0].items() if f["traded"]}


def last_hour_stats(times, bp, offset_fn, min_hours: int = 6) -> tuple:
    """(days, median, 90th percentile) of the spread, in basis points, of the LAST traded hour of every broker day that has at least `min_hours` such hours: the hour in which a daily strategy trades.  `offset_fn` maps a UTC
    datetime to the broker's offset in hours; without it (or without hours, or without a qualifying day) there is no statistic."""
    import numpy as np
    import pandas as pd
    t = np.asarray(times)
    if offset_fn is None or not len(t):
        return 0, None, None
    off = np.array([offset_fn(x.to_pydatetime()) for x in pd.to_datetime(t, unit="s")])
    fr = pd.DataFrame({"day": (t + off * 3600) // 86400, "time": t, "bp": np.asarray(bp)}).sort_values("time")        # day = the number of the broker's calendar day
    sizes = fr.groupby("day").size()
    last = fr.groupby("day").tail(1)
    last = last[last["day"].isin(sizes[sizes >= min_hours].index)]
    if not len(last):
        return 0, None, None
    return int(len(last)), float(np.median(last["bp"])), float(np.percentile(last["bp"], 90))


def spread_table(bid, ask, offset_fn=None, min_hours: int = 6) -> dict:
    """The spread of one market from its two sides, both as pandas frames of build() (time, close, traded): over the hours that are traded on BOTH sides, the closing ASK minus the closing BID.  n hours, the share of hours
    with ASK below BID or equal to it, the median of the spread in price units and in basis points of the BID close, the 90th percentile in basis points, and the same median by calendar year (UTC) with the share of zero-spread
    hours of that year.  A year in which at least ZERO_YEAR of the hours have ASK equal to BID carries no information about the spread (the earliest years of some series have one price on both sides): the INFORMATIVE years are the
    others, and `info_*` are the statistics over their hours.  With `offset_fn` (UTC datetime -> the broker's offset in hours) also the spread of the LAST traded hour of every broker day with at least `min_hours` such hours
    (`close_*` over all hours, `info_close_*` over the informative years): the hour in which a daily strategy trades."""
    import numpy as np
    import pandas as pd
    b = bid[bid["traded"]][["time", "close"]].rename(columns={"close": "bid"})
    a = ask[ask["traded"]][["time", "close"]].rename(columns={"close": "ask"})
    j = b.merge(a, on="time", how="inner")
    if not len(j):
        return {"n": 0, "neg_share": None, "median_abs": None, "median_bp": None, "p90_bp": None, "by_year": {}, "zero_share": None, "close_n": 0, "close_median_bp": None, "close_p90_bp": None,
                "info_years": [], "info_n": 0, "info_median_bp": None, "info_p90_bp": None, "info_close_n": 0, "info_close_median_bp": None, "info_close_p90_bp": None}
    spr = j["ask"] - j["bid"]
    bp = 1e4 * spr / j["bid"]
    year = pd.to_datetime(j["time"], unit="s").dt.year
    by = {int(y): {"n": int((year == y).sum()), "median_bp": float(np.median(bp[year == y])), "median_abs": float(np.median(spr[year == y])), "zero_share": float((spr[year == y] == 0).mean())} for y in sorted(set(year))}
    info_years = [y for y in by if by[y]["zero_share"] < ZERO_YEAR]
    mask = year.isin(info_years).values
    times, bpv = j["time"].values, bp.values
    cn, cm, cp = last_hour_stats(times, bpv, offset_fn, min_hours)
    icn, icm, icp = last_hour_stats(times[mask], bpv[mask], offset_fn, min_hours)
    return {"n": int(len(j)), "neg_share": float((spr < 0).mean()), "median_abs": float(np.median(spr)), "median_bp": float(np.median(bp)), "p90_bp": float(np.percentile(bp, 90)), "by_year": by,
            "zero_share": float((spr == 0).mean()), "close_n": cn, "close_median_bp": cm, "close_p90_bp": cp,
            "info_years": info_years, "info_n": int(mask.sum()), "info_median_bp": float(np.median(bpv[mask])) if mask.any() else None, "info_p90_bp": float(np.percentile(bpv[mask], 90)) if mask.any() else None,
            "info_close_n": icn, "info_close_median_bp": icm, "info_close_p90_bp": icp}


def render_spreads(tables: dict, now: dt.datetime) -> str:
    """The spread report: one line per market with the measured medians (all hours; the informative years only; the last hour of the broker's day in them) next to the costs the sieve accepted, then the median by year in basis
    points and the years that carry no information.  The comparison with the accepted cost uses the closing-hour median of the informative years when it exists, else their median, else the median of all hours."""
    L = ["T-577: СПРЕД НЕ-ВАЛЮТНЫХ РЫНКОВ ПО СВЕЧАМ DUKASCOPY (scripts/duka_candles_fetch.py --spreads, %s)" % now.strftime("%d.%m.%Y %H:%M"),
         "ПРОИСХОЖДЕНИЕ: часовые свечи сторон BID и ASK одного фида (D:\\Nevod_duka_bars\\bars), полный спред = закрытие ASK минус закрытие BID в часе, торговом на обеих сторонах; б.п. = десятитысячные доли закрытия BID; "
         "это спред в последней сделке часа, а не средний спред часа. 'Годы с данными' - годы, где ASK равен BID меньше чем в половине часов (в самых ранних годах некоторых рядов цена на обеих сторонах одна, спред там нулевой не по "
         "рынку); 'закрытие суток' - медиана по суткам брокера (UTC плюс его сдвиг, сутки не менее чем с 6 общими часами) спреда ПОСЛЕДНЕГО торгового часа суток, то есть часа, в котором торгует дневная стратегия, в годах с данными; "
         "принятое ситом сравнивается с ним, а без него с медианой лет с данными, а без неё с медианой всех часов", ""]
    L.append("%-7s %9s %8s %12s %14s %14s %7s  %s" % ("рынок", "часов", "ASK<BID", "медиана б.п.", "годы с данными", "закрытие суток", "суток", "принято ситом (полная сделка, б.п.)"))
    for mk, t in tables.items():
        if not t["n"]:
            L.append("%-7s нет общих торговых часов двух сторон" % mk)
            continue
        acc = ACCEPTED_BP.get(mk)
        im, cm = t.get("info_median_bp"), t.get("info_close_median_bp")
        ref = cm if cm is not None else (im if im is not None else t["median_bp"])
        L.append("%-7s %9d %7.2f%% %12.2f %14s %14s %7d  %s" % (mk, t["n"], 100.0 * t["neg_share"], t["median_bp"], "-" if im is None else "%.2f" % im, "-" if cm is None else "%.2f" % cm, t.get("info_close_n", 0),
                                                              "-" if acc is None else "%.1f (измерено %s)" % (acc, "выше" if ref > acc else "не выше")))
    L += ["", "Медиана полного спреда по годам (UTC), б.п.:"]
    for mk, t in tables.items():
        if t["n"]:
            L.append("%-7s %s" % (mk, "  ".join("%d:%.1f" % (y, v["median_bp"]) for y, v in t["by_year"].items())))
    flat = ["%s: %s" % (mk, ",".join(str(y) for y, v in t["by_year"].items() if v.get("zero_share", 0.0) >= ZERO_YEAR)) for mk, t in tables.items()
            if t["n"] and any(v.get("zero_share", 0.0) >= ZERO_YEAR for v in t["by_year"].values())]
    L += ["", "Годы, где у половины часов и более спред равен нулю (ASK = BID, о спреде этих лет данных нет): %s" % ("; ".join(flat) if flat else "нет")]
    return "\n".join(L) + "\n"


def parse_month(s: str) -> tuple:
    y, m = s.split("-")
    if not 1 <= int(m) <= 12:
        raise ValueError("month out of 1..12: %s" % s)
    return int(y), int(m)


def self_test() -> int:
    import tempfile
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    def body(recs):
        """A monthly file: recs = [(offset s, open, close, low, high, volume)] as the file holds them."""
        return lzma.compress(b"".join(REC.pack(*r) for r in recs))

    def nap(_s):
        pass

    def scripted_of(seq):
        """A get(path) that answers from a list; an exception in the list is raised."""
        def get(path):
            x = seq.pop(0)
            if isinstance(x, Exception):
                raise x
            return x
        return get

    # --- month arithmetic and paths
    check(ym(mi(2011, 12)) == (2011, 12) and ym(mi(2011, 12) + 1) == (2012, 1) and ym(mi(2012, 1) - 1) == (2011, 12) and ym(mi(2000, 1)) == (2000, 1), "mi/ym: a round trip, December rolls into January")
    check(month_range((2011, 11), (2012, 2)) == [(2011, 11), (2011, 12), (2012, 1), (2012, 2)] and month_range((2015, 3), (2015, 3)) == [(2015, 3)] and month_range((2015, 4), (2015, 3)) == [],
          "month_range: inclusive at both ends, empty when reversed")
    check(days_in(2020, 2) == 29 and days_in(2021, 2) == 28 and days_in(2020, 12) == 31 and days_in(2015, 3) == 31 and days_in(2015, 4) == 30 and days_in(1900, 2) == 28, "days_in: leap years, December, a short month")
    check(month_start(2015, 3) == 1425168000 and month_start(1970, 1) == 0, "month_start: 2015-03-01 00:00 UTC is 1425168000")
    check(feed_path("XAUUSD", 2012, 3) == "/datafeed/XAUUSD/2012/02/BID_candles_hour_1.bi5" and feed_path("BRENTCMDUSD", 2020, 1) == "/datafeed/BRENTCMDUSD/2020/00/BID_candles_hour_1.bi5"
          and feed_path("X", 2020, 12) == "/datafeed/X/2020/11/BID_candles_hour_1.bi5", "feed_path: the month of the feed is ZERO-based, the side is BID, hourly candles")
    check(raw_path("A", 2015, 3, "C") == os.path.join("C", "raw", "A", "2015-03.bi5") and raw_path("A", 2015, 11, "C").endswith("2015-11.bi5"), "raw_path: raw/<instrument>/<year>-<month 1-based>.bi5")
    check(is_filler(1.0, 1.0, 1.0, 1.0, 0) and not is_filler(1.0, 1.0, 1.0, 1.0, 0.01) and not is_filler(1.0, 1.1, 1.0, 1.0, 0) and not is_filler(1.0, 1.0, 0.9, 1.0, 0)
          and not is_filler(1.0, 1.0, 1.0, 1.1, 0) and not is_filler(1.1, 1.0, 1.0, 1.0, 0) and not is_filler(1.0, 1.0, 0.9, 0.9, 0) and not is_filler(1.0, 1.1, 1.1, 1.0, 0),
          "is_filler: zero volume AND flat; any movement or any volume is a traded bar")

    # --- the decoder: the field order of the record is open, close, low, high
    one = body([(5 * 3600, 62178, 62100, 62000, 62300, 0.5)])
    got = decode_month(one, 1000, 2015, 3)
    check(got == [(1425168000 + 18000, 62.178, 62.3, 62.0, 62.1, 0.5)], "decode_month: the record (open, close, low, high) comes out as (open, high, low, close) divided by the divisor, the time is the month start plus the offset")
    flat = body([(0, 1250, 1250, 1250, 1250, 0.0), (3600, 1250, 1250, 1250, 1250, 0.0)])
    check(len(decode_month(flat, 1000, 2001, 1)) == 2 and decode_month(flat, 1000, 2001, 1)[0][1] == 1.25, "decode_month: a placeholder file decodes (1.25 after the divisor of 1000)")
    for tag, b in (("empty", b""), ("html", b"<html><body><h1>503 Service Unavailable</h1>"), ("truncated", one[:-6]), ("not a whole record", lzma.compress(b"\x00" * 25)), ("no records", lzma.compress(b""))):
        try:
            decode_month(b, 1000, 2015, 3)
            check(False, "decode_month: a bad body (%s) must raise BadBody" % tag)
        except BadBody:
            pass
        except Exception as exc:                                # noqa: BLE001
            check(False, "decode_month: a bad body (%s) raised %s instead of BadBody" % (tag, type(exc).__name__))
    for tag, recs in (("off the hour", [(3601, 1, 1, 1, 1, 0.0)]), ("not increasing", [(7200, 1, 1, 1, 1, 0.0), (3600, 1, 1, 1, 1, 0.0)]), ("repeated", [(3600, 1, 1, 1, 1, 0.0), (3600, 1, 1, 1, 1, 0.0)]),
                      ("beyond the month", [(31 * 86400, 1, 1, 1, 1, 0.0)])):
        try:
            decode_month(body(recs), 1000, 2015, 3)
            check(False, "decode_month: a layout break (%s) must raise BadLayout" % tag)
        except BadLayout:
            pass
    check(len(decode_month(body([(30 * 86400 + 23 * 3600, 1, 1, 1, 1, 0.0)]), 1000, 2015, 3)) == 1, "decode_month: the last hour of a 31-day month is inside it")
    try:
        decode_month(body([(30 * 86400 + 23 * 3600, 1, 1, 1, 1, 0.0)]), 1000, 2015, 4)
        check(False, "decode_month: offset 30 days 23 h is outside April (30 days)")
    except BadLayout:
        pass
    buried = body([(3600 * i, 100, 100, 100, 100, 0.0) for i in range(300)] + [(3600 * (300 + i), 100, 150, 90, 120, 1.0) for i in range(10)])
    try:
        decode_month(buried, 1000, 2015, 3)
        check(False, "decode_month: 10 broken bars among 300 fillers are 100 percent of the traded bars, a layout break")
    except BadLayout:
        pass
    swapped = body([(3600 * i, 100, 150, 90, 120, 1.0) for i in range(10)])       # close 150 above the high 120: the order cannot be (open, close, low, high)
    try:
        decode_month(swapped, 1000, 2015, 3)
        check(False, "decode_month: a file whose traded bars all break the OHLC order is a layout break")
    except BadLayout:
        pass
    sane = body([(3600 * i, 100, 110, 90, 120, 1.0) for i in range(99)] + [(3600 * 99, 100, 150, 90, 120, 1.0)])
    check(len(decode_month(sane, 1000, 2015, 3)) == 100, "decode_month: one broken bar in a hundred is data, not a layout break")
    edge = body([(3600 * i, 100, 110, 90, 120, 1.0) for i in range(80)] + [(3600 * (80 + i), 100, 150, 90, 120, 1.0) for i in range(4)])
    check(len(decode_month(edge, 1000, 2015, 3)) == 84, "decode_month: 4 broken bars of 84 (4.8 percent) are still under the 5 percent limit")
    check(len(decode_month(body([(3600 * i, 100, 110, 90, 120, 1.0) for i in range(76)] + [(3600 * (76 + i), 100, 150, 90, 120, 1.0) for i in range(4)]), 1000, 2015, 3)) == 80,
          "decode_month: 4 broken bars of 80 are exactly 5 percent and pass (more than 5 percent is the limit)")
    try:
        decode_month(body([(3600 * i, 100, 110, 90, 120, 1.0) for i in range(75)] + [(3600 * (75 + i), 100, 150, 90, 120, 1.0) for i in range(5)]), 1000, 2015, 3)
        check(False, "decode_month: 5 broken bars of 80 (6.25 percent) must be a layout break")
    except BadLayout:
        pass

    for tag, rec in (("low above open", (100, 110, 101, 120)), ("low above close", (110, 100, 105, 120)), ("high below open", (110, 100, 90, 105)), ("high below close", (100, 110, 90, 105))):
        try:
            decode_month(body([(3600 * i,) + rec + (1.0,) for i in range(10)]), 1000, 2015, 3)
            check(False, "decode_month: ten bars with %s must be a layout break" % tag)
        except BadLayout:
            pass
    for tag, (o, h, l, c) in (("low above open", (1.00, 1.20, 1.01, 1.10)), ("low above close", (1.10, 1.20, 1.05, 1.00)), ("high below open", (1.10, 1.05, 0.90, 1.00)), ("high below close", (1.00, 1.05, 0.90, 1.10))):
        check(month_facts([(0, o, h, l, c, 1.0)])["viol"] == 1, "month_facts: a bar with %s is counted as broken" % tag)
    check(month_facts([(0, 1.1, 1.2, 1.0, 1.15, 1.0), (3600, 1.1, 1.1, 1.1, 1.1, 1.0)])["viol"] == 0, "month_facts: sane bars (and a flat traded one) are not broken")

    # --- the facts of a month
    mix = decode_month(body([(0, 1000, 1000, 1000, 1000, 0.0), (3600, 1000, 1010, 995, 1020, 2.0), (7200, 1010, 1010, 1010, 1010, 0.0), (10800, 1010, 1010, 1010, 1010, 0.5), (14400, 0, 0, 0, 0, 0.0)]), 1000, 2015, 3)
    ft = month_facts(mix)
    check(ft["records"] == 5 and ft["traded"] == 2 and ft["first"] == 1425168000 + 3600 and ft["last"] == 1425168000 + 10800, "month_facts: a flat zero-volume bar is a filler, a flat bar with volume is traded; first and last are traded hours")
    check(ft["lo"] == 0.995 and ft["hi"] == 1.02 and ft["viol"] == 0 and ft["zeros"] == 0, "month_facts: the lowest low and the highest high of the TRADED bars only")
    zf = month_facts(decode_month(body([(0, 0, 0, 0, 0, 1.0), (3600, 1000, 1000, 1000, 1000, 1.0)]), 1000, 2015, 3))
    check(zf["zeros"] == 1 and zf["traded"] == 2 and zf["lo"] == 0.0, "month_facts: a traded bar with a zero price is counted")
    vf = month_facts(decode_month(sane, 1000, 2015, 3))
    check(vf["viol"] == 1 and vf["traded"] == 100, "month_facts: a bar with an impossible OHLC order is counted")
    ph = month_facts(decode_month(flat, 1000, 2001, 1))
    check(ph["traded"] == 0 and ph["first"] is None and ph["last"] is None and ph["lo"] is None and ph["hi"] is None, "month_facts: a placeholder month has no traded hour, no first, no last")

    # --- the plan
    FIRST, END_T = (2013, 1), (2013, 6)
    tr, pl = {"traded": 5}, {"traded": 0}
    check(plan(FIRST, {}, END_T) == [(2012, 10), (2012, 11), (2012, 12), (2013, 1), (2013, 2), (2013, 3), (2013, 4), (2013, 5), (2013, 6)],
          "plan: an empty cache asks for the whole range and the 3 months before the first one")
    check(plan(FIRST, {}, END_T, boundary=False) == month_range(FIRST, END_T), "plan: without the boundary scan only the range")
    full = {k: tr for k in month_range(FIRST, END_T)}
    full.update({(2012, 12): pl, (2012, 11): pl, (2012, 10): pl})
    check(plan(FIRST, full, END_T) == [], "plan: the range on disk and 3 placeholders before the first traded month - nothing to ask")
    two = dict(full)
    del two[(2012, 10)]
    check(plan(FIRST, two, END_T) == [(2012, 10)], "plan: only 2 placeholders before the first traded month on disk - the third is asked")
    early = dict(full)
    early[(2012, 12)] = tr
    check(plan(FIRST, early, END_T) == [(2012, 9)], "plan: a traded month before the declared first one moves the anchor back; the placeholders 2012-11 and 2012-10 are on disk, so only 2012-09 is asked")
    late = {k: (tr if k >= (2013, 3) else pl) for k in month_range(FIRST, END_T)}
    late.update({(2012, 12): pl, (2012, 11): pl, (2012, 10): pl})
    check(plan(FIRST, late, END_T) == [], "plan: an instrument that starts later than declared - the placeholders before its first traded month are the range itself")
    check(plan(FIRST, {k: tr for k in month_range(FIRST, END_T) if k != (2013, 4)}, END_T)[-1] == (2013, 4), "plan: a month of the range that is missing stays in the plan")
    check(plan((2000, 2), {}, (2000, 3)) == [(2000, 1), (2000, 2), (2000, 3)], "plan: the backward scan stops at the floor (2000-01)")
    check(plan(FIRST, {(2013, 6): tr}, END_T) == [(2013, 1), (2013, 2), (2013, 3), (2013, 4), (2013, 5)], "plan: a boundary month that is also a missing month of the range is asked once")
    check(plan(FIRST, {k: tr for k in month_range((2012, 1), END_T)}, END_T) == [(2011, 10), (2011, 11), (2011, 12)], "plan: a traded history running before the declared first month is followed back 3 months at a time")
    check(plan(FIRST, {(2013, 1): pl, (2012, 12): pl, (2012, 11): pl, (2012, 10): pl}, (2013, 1)) == [], "plan: no traded month at all is judged from the declared first month and still ends")

    # --- fetch_month with a scripted feed
    with tempfile.TemporaryDirectory() as td:
        good = body([(3600 * i, 62178, 62100, 62000, 62300, 0.5) for i in range(48)])
        seq = [(503, b"<html>No server is available</html>"), TimeoutError("t"), (200, b"<html>half"), (429, b""), (200, good)]
        naps = []

        def scripted(path, seq=seq):
            x = seq.pop(0)
            if isinstance(x, Exception):
                raise x
            return x
        calls = []
        r = fetch_month("BRENTCMDUSD", 1000, 2015, 3, td, scripted, sleep=naps.append, retries=5, backoff=2.0, take=lambda: calls.append(1))
        check(r[0] == "ok" and r[1]["traded"] == 48 and len(calls) == 5 and naps == [2.0, 4.0, 6.0, 8.0], "fetch_month: 503, a timeout, a half body and a 429 are failed attempts with growing pauses, the fifth answer is taken")
        with open(raw_path("BRENTCMDUSD", 2015, 3, td), "rb") as f:
            check(f.read() == good, "fetch_month: the raw body is written exactly as it came")
        check(not os.path.exists(raw_path("BRENTCMDUSD", 2015, 3, td) + ".tmp"), "fetch_month: no .tmp left behind")
        asked = []

        def always404(path):
            asked.append(path)
            return 404, b"<!DOCTYPE html>"
        r = fetch_month("X", 1000, 2015, 3, td, always404, sleep=nap, retries=3)
        check(r == ("gone", 1) and len(asked) == 3 and not os.path.exists(raw_path("X", 2015, 3, td)) and asked[0] == "/datafeed/X/2015/02/BID_candles_hour_1.bi5",
              "fetch_month: three 404s are ONE confirmation: retried, nothing written, the path is the zero-based one")
        check(confirmed_absent("X", td) == set() and load_absent(td)["X/2015-03"]["n"] == 1, "confirmed_absent: one confirmation is not final")
        r = fetch_month("X", 1000, 2015, 3, td, always404, sleep=nap, retries=2)
        check(r == ("gone", 2) and confirmed_absent("X", td) == {(2015, 3)} and confirmed_absent("OTHER", td) == set() and len(load_absent(td)["X/2015-03"]["last"]) == 19,
              "fetch_month: the second call that ends in 404 makes the month final, for that instrument only, with the time of the last one")
        seq2 = [(404, b"x"), (503, b""), (503, b"")]
        r = fetch_month("W", 1000, 2015, 3, td, lambda p, q=seq2: q.pop(0), sleep=nap, retries=3)
        check(r == ("refused", "http 503") and "W/2015-03" not in load_absent(td), "fetch_month: a 404 followed by refusals is a refusal, not a confirmation")
        seq3 = [(404, b"x"), (503, b""), (404, b"x")]
        r = fetch_month("W", 1000, 2015, 3, td, lambda p, q=seq3: q.pop(0), sleep=nap, retries=3)
        check(r == ("gone", 1), "fetch_month: two 404s with a refusal between them, the last answer a 404, are one confirmation")
        r = fetch_month("V", 1000, 2015, 3, td, lambda p: (404, b"x"), sleep=nap, retries=1)
        check(r == ("refused", "http 404") and "V/2015-03" not in load_absent(td), "fetch_month: a single 404 is not enough")
        r = fetch_month("S", 1000, 2015, 3, td, scripted_of([(404, b"x"), (404, b"x"), (503, b"")]), sleep=nap, retries=3)
        check(r == ("refused", "http 503") and "S/2015-03" not in load_absent(td), "fetch_month: two 404s and then a refusal are a refusal")
        r = fetch_month("S", 1000, 2015, 3, td, scripted_of([(404, b"x"), (404, b"x"), TimeoutError("t")]), sleep=nap, retries=3)
        check(r == ("refused", "TimeoutError") and "S/2015-03" not in load_absent(td), "fetch_month: two 404s and then an error are a refusal (the last answer decides)")
        seq4 = [(404, b"x"), (404, b"x"), (200, good)]
        r = fetch_month("U", 1000, 2015, 3, td, lambda p, q=seq4: q.pop(0), sleep=nap, retries=3)
        check(r[0] == "ok" and "U/2015-03" not in load_absent(td), "fetch_month: a good file after 404s wins and leaves no absent mark")
        check(note_gone(td, "T", 2015, 3, dt.datetime(2026, 10, 11, 12, 0, 0)) == 1 and note_gone(td, "T", 2015, 3, dt.datetime(2026, 10, 11, 12, 5, 0)) == 2
              and load_absent(td)["T/2015-03"] == {"n": 2, "last": "2026-10-11 12:05:00"} and not os.path.exists(absent_path(td) + ".tmp"), "note_gone: counts up and keeps the time of the last, atomically")
        with open(absent_path(td), "w") as f:
            f.write("not json")
        check(load_absent(td) == {} and confirmed_absent("X", td) == set(), "load_absent: a damaged store is an empty store")
        with open(absent_path(td), "w") as f:
            f.write("[1, 2]")
        check(load_absent(td) == {}, "load_absent: a JSON that is not an object is an empty store")
        os.remove(absent_path(td))
        r = fetch_month("X", 1000, 2015, 3, td, lambda p: (_ for _ in ()).throw(ConnectionResetError("r")), sleep=nap, retries=2)
        check(r == ("refused", "ConnectionResetError") and not os.path.exists(raw_path("X", 2015, 3, td)), "fetch_month: a reset every time is a refusal named by the error")
        r = fetch_month("X", 1000, 2015, 3, td, lambda p: (200, b""), sleep=nap, retries=2)
        check(r[0] == "refused" and "bad body" in r[1], "fetch_month: an empty answer 200 is a bad body, not an empty month")
        r = fetch_month("X", 1000, 2015, 3, td, lambda p: (200, swapped), sleep=nap, retries=3)
        check(r[0] == "suspect" and os.path.exists(os.path.join(td, "suspect", "X", "2015-03.bi5")) and not os.path.exists(raw_path("X", 2015, 3, td)), "fetch_month: a layout break is kept in suspect/ and never enters raw/")
        r = fetch_month("X", 1000, 2015, 3, td, lambda p: (200, flat), sleep=nap, retries=1)
        check(r[0] == "ok" and r[1]["traded"] == 0, "fetch_month: a placeholder month is an answer: written, with no traded hour")
        r = fetch_month("Y", 1000, 2015, 3, td, lambda p: (503, b""), sleep=nap, retries=0)
        check(r == ("refused", "no attempt"), "fetch_month: no attempts, no answer")

        # --- on_disk and the lock of truth
        write_atomic(os.path.join(td, "raw", "Z", "2015-02.bi5"), good)
        write_atomic(os.path.join(td, "raw", "Z", "2015-04.bi5"), flat)
        write_atomic(os.path.join(td, "raw", "Z", "2015-05.bi5"), b"garbage")
        write_atomic(os.path.join(td, "raw", "Z", "notes.txt"), b"x")
        d, b = on_disk("Z", 1000, td)
        check(sorted(d) == [(2015, 2), (2015, 4)] and d[(2015, 2)]["traded"] == 48 and d[(2015, 4)]["traded"] == 0 and b == [(2015, 5)], "on_disk: the files that decode are the cache, the ones that do not are named, other names are ignored")
        check(on_disk("NOPE", 1000, td) == ({}, []), "on_disk: an instrument never fetched has an empty cache")
        note_gone(td, "Z", 2015, 6)
        note_gone(td, "Z", 2015, 6)
        note_gone(td, "Z", 2015, 7)
        note_gone(td, "Z", 2015, 2)
        note_gone(td, "Z", 2015, 2)
        note_gone(td, "Z", 2015, 8)
        note_gone(td, "Z", 2015, 8)
        d, b = on_disk("Z", 1000, td)
        d[(2015, 6)]["traded"] = 5
        check(d[(2015, 8)]["traded"] == 0 and ABSENT_FACTS["traded"] == 0 and d[(2015, 6)] is not d[(2015, 8)], "on_disk: every absent month gets its own facts (changing one changes no other)")
        del d[(2015, 8)]
        d[(2015, 6)]["traded"] = 0
        check(d[(2015, 6)]["absent"] is True and d[(2015, 6)]["traded"] == 0 and (2015, 7) not in d and d[(2015, 2)]["absent"] is False and d[(2015, 2)]["traded"] == 48,
              "on_disk: a month confirmed absent is on disk as an empty month, one confirmation is not, and a raw file wins over an absent mark")
        check(d[(2015, 4)]["absent"] is False and sorted(d) == [(2015, 2), (2015, 4), (2015, 6)] and b == [(2015, 5)], "on_disk: the absent mark does not touch the bad files")
        note_gone(td, "Z", 2015, 5)
        note_gone(td, "Z", 2015, 5)
        d, b = on_disk("Z", 1000, td)
        check((2015, 5) not in d and b == [(2015, 5)], "on_disk: a month whose file does not decode is bad, not absent, even if it was once marked absent")
        os.remove(absent_path(td))

        # --- the run loop with a scripted feed
        mk = {"M1": ("INSTR1", 1000, (2015, 1), (0.0, 1e9))}
        feed_state = {"calls": 0}

        def flaky(path):
            feed_state["calls"] += 1
            if feed_state["calls"] <= 4:
                return 503, b""
            return 200, good
        pauses = []
        rc = run(mk, td, (2015, 3), None, False, passes=4, pause=7.0, get_fn=flaky, workers=1, rate=1000.0, sleep=pauses.append, retries=1, backoff=0.0, log=lambda s: None)
        check(rc == 0 and on_disk("INSTR1", 1000, td)[0].keys() == {(2015, 1), (2015, 2), (2015, 3)}, "run: refused months are asked again in the next pass until the cache is complete (exit 0)")
        check([x for x in pauses if x == 7.0] == [7.0, 7.0], "run: a pause after each pass that leaves something missing (two), none after the pass that completes the cache")
        mk2 = {"M2": ("INSTR2", 1000, (2015, 1), (0.0, 1e9))}
        pauses2 = []
        rc = run(mk2, td, (2015, 2), None, False, passes=3, pause=9.0, get_fn=lambda p: (503, b""), workers=1, rate=1000.0, sleep=pauses2.append, retries=1, backoff=0.0, log=lambda s: None)
        check(rc == 2 and pauses2.count(9.0) == 2, "run: passes spent with months missing is exit 2, with a pause between passes and none after the last")
        mk3 = {"M3": ("INSTR3", 1000, (2015, 1), (0.0, 1e9))}
        rc = run(mk3, td, (2015, 1), None, False, passes=2, pause=1.0, get_fn=lambda p: (200, swapped), workers=1, rate=1000.0, sleep=nap, retries=1, backoff=0.0, log=lambda s: None)
        check(rc == 3, "run: a suspect file is exit 3")
        rc = run(mk, td, (2015, 3), None, False, passes=2, pause=1.0, get_fn=lambda p: (503, b""), workers=1, rate=1000.0, sleep=nap, retries=1, backoff=0.0, log=lambda s: None)
        check(rc == 0, "run: a complete cache is exit 0 without a single request")
        mk13 = {"M13": ("INSTR13", 1000, (2015, 1), (0.0, 1e9))}
        rc = run(mk13, td, (2015, 2), None, False, passes=1, pause=1.0, get_fn=lambda p: (200, good), workers=1, rate=1000.0, sleep=nap, retries=1, backoff=0.0, log=lambda s: None)
        check(rc == 0 and sorted(on_disk("INSTR13", 1000, td)[0]) == [(2015, 1), (2015, 2)], "run: the last pass that completes the cache ends with exit 0")
        mk15 = {"M15": ("INSTR15", 1000, (2015, 1), (0.0, 1e9))}
        asked15 = []
        inner15 = scripted_of([(200, swapped), (503, b""), (200, good)])
        rc = run(mk15, td, (2015, 2), None, False, passes=3, pause=1.0, get_fn=lambda p: asked15.append(p) or inner15(p), workers=1, rate=1000.0, sleep=nap, retries=1, backoff=0.0, log=lambda s: None, shuffle=False)
        check(rc == 3 and len(asked15) == 3 and asked15[2] == feed_path("INSTR15", 2015, 2),
              "run: a suspect file of an earlier pass is not asked again and still makes the exit code 3 after a later pass that found none")
        mk18 = {"M18": ("INSTR18", 1000, (2015, 1), (0.0, 1e9))}
        rc = run(mk18, td, (2015, 2), None, False, passes=2, pause=1.0, get_fn=lambda p: (200, swapped) if "/2015/00/" in p else (503, b""), workers=1, rate=1000.0, sleep=nap, retries=1, backoff=0.0, log=lambda s: None, shuffle=False)
        check(rc == 3, "run: a suspect file and a month that stays missing when the passes are spent - exit 3 (the file needs a human first)")
        walk_pauses = []

        def walk(path):
            parts = path.split("/")
            return (200, good) if (int(parts[3]), int(parts[4]) + 1) >= (2014, 11) else (200, flat)
        mk16 = {"M16": ("INSTR16", 1000, (2015, 1), (0.0, 1e9))}
        rc = run(mk16, td, (2015, 1), None, True, passes=5, pause=9.0, get_fn=walk, workers=1, rate=1000.0, sleep=walk_pauses.append, retries=1, backoff=0.0, log=lambda s: None)
        check(rc == 0 and [x for x in walk_pauses if x == 9.0] == [] and sorted(on_disk("INSTR16", 1000, td)[0]) == [(2014, 8), (2014, 9), (2014, 10), (2014, 11), (2014, 12), (2015, 1)],
              "run: the backward scan walks to the start of the history without a pause (a pause is for refusals and for 404 confirmations)")
        order1, order2 = [], []
        mk7 = {"M7": ("INSTR7", 1000, (2015, 1), (0.0, 1e9))}
        run(mk7, td, (2015, 12), None, False, passes=1, pause=1.0, get_fn=lambda p: order1.append(p) or (503, b""), workers=1, rate=1000.0, sleep=nap, retries=1, backoff=0.0, log=lambda s: None)
        run(mk7, td, (2015, 12), None, False, passes=1, pause=1.0, get_fn=lambda p: order2.append(p) or (503, b""), workers=1, rate=1000.0, sleep=nap, retries=1, backoff=0.0, log=lambda s: None, shuffle=False)
        check(len(order1) == 12 and sorted(order1) == order2 and order1 != order2 and order2 == [feed_path("INSTR7", 2015, k) for k in range(1, 13)],
              "run: a pass asks the months in a shuffled order (the same months), and in plan order when asked not to shuffle")
        tripped = {"n": 0}

        def dead(path):
            tripped["n"] += 1
            return 503, b""
        res = run_pass([("M4", "INSTR4", 1000, 2010, i) for i in range(1, 13)] * 3, td, dead, workers=1, sleep=nap, retries=1, backoff=0.0, streak=Streak(5), log=lambda s: None)
        check(tripped["n"] == 5 and res["skipped"] == 31 and len(res["refused"]) == 5 and res["refused"][0] == ("M4", 2010, 1, "http 503"), "run_pass: 5 refusals in a row end the pass (the rest is skipped, not asked), a refusal is (market, year, month, why)")
        g404 = run_pass([("M6", "INSTR6", 1000, 2010, i) for i in range(1, 11)], td, lambda p: (404, b"x"), workers=1, sleep=nap, retries=2, backoff=0.0, streak=Streak(3), log=lambda s: None)
        check(len(g404["gone"]) == 10 and g404["skipped"] == 0 and g404["refused"] == [] and g404["ok"] == 0, "run_pass: 404s are answers of a live server - they never trip the streak of refusals")
        mk6 = {"M8": ("INSTR8", 1000, (2010, 1), (0.0, 1e9))}
        pauses6 = []
        rc = run(mk6, td, (2010, 1), None, False, passes=4, pause=5.0, get_fn=lambda p: (404, b"x"), workers=1, rate=1000.0, sleep=pauses6.append, retries=2, backoff=0.0, log=lambda s: None)
        check(rc == 0 and [x for x in pauses6 if x == 5.0] == [5.0] and (2010, 1) in confirmed_absent("INSTR8", td), "run: a month the feed says 404 for is final after two passes (one pause between them) and the run ends complete")
        r3 = run_pass([("M9", "INSTR9", 1000, 2015, i) for i in (1, 2, 3)], td, lambda p: (200, good), workers=1, sleep=nap, retries=1, backoff=0.0, log=lambda s: None)
        check(r3["ok"] == 3 and r3["refused"] == [] and r3["gone"] == [] and r3["suspect"] == [] and r3["skipped"] == 0 and sorted(on_disk("INSTR9", 1000, td)[0]) == [(2015, 1), (2015, 2), (2015, 3)],
              "run_pass: every answered month is counted and written")
        gate = threading.Barrier(2, timeout=10)

        def meet(path):
            gate.wait()
            return 200, good
        rw = run_pass([("M9", "INSTR12", 1000, 2015, i) for i in (1, 2)], td, meet, workers=2, sleep=nap, retries=1, backoff=0.0, log=lambda s: None)
        check(rw["ok"] == 2, "run_pass: the workers run side by side (two requests are in flight at once)")
        logged = []
        run_pass([("M9", "INSTR10", 1000, 2000 + i // 12, i % 12 + 1) for i in range(50)], td, lambda p: (200, good), workers=1, sleep=nap, retries=1, backoff=0.0, log=logged.append)
        check(len(logged) == 2 and logged[0].startswith("[candles] 25 of 50") and logged[1].startswith("[candles] 50 of 50"), "run_pass: a progress line every 25 months")
        logged2 = []
        r4 = run_pass([("M9", "INSTR11", 1000, 2015, 1)], td, lambda p: (200, swapped), workers=1, sleep=nap, retries=1, backoff=0.0, log=logged2.append)
        check(len(r4["suspect"]) == 1 and r4["suspect"][0][:3] == ("M9", 2015, 1) and r4["refused"] == [] and logged2 and logged2[0].startswith("[candles] SUSPECT M9 2015-01"), "run_pass: a suspect file is listed and logged")
        mkk = {"MK": ("INSTRK", 1000, (2015, 1), (0.0, 1e9))}
        check(keys_to_ask(mkk, td, (2015, 3), (2015, 2), False) == [("MK", "INSTRK", 1000, 2015, 2), ("MK", "INSTRK", 1000, 2015, 3)], "keys_to_ask: the override of the first month wins, and no boundary when not asked")
        check(len(keys_to_ask(mkk, td, (2015, 3), None, True)) == 3 + BOUNDARY_STOP and keys_to_ask(mkk, td, (2015, 3), None, False)[0][3:] == (2015, 1), "keys_to_ask: the declared first month, and the boundary months only when asked")
        sd = Streak()
        for _ in range(ABORT_AFTER - 1):
            sd.note(False)
        check(sd.limit == ABORT_AFTER and not sd.tripped(), "Streak: the default limit is ABORT_AFTER, one refusal short of it is not a trip")
        sd.note(False)
        check(sd.tripped(), "Streak: ABORT_AFTER refusals in a row trip it")
        st = Streak(3)
        st.note(False)
        st.note(False)
        st.note(True)
        st.note(False)
        check(not st.tripped(), "Streak: a success resets the count")
        st.note(False)
        st.note(False)
        check(st.tripped(), "Streak: the limit trips")

        # --- facts, status, report, build
        w = {"M5": ("INSTR5", 1000, (2015, 1), (50.0, 70.0))}
        ok_m = body([(3600 * i, 62178, 62100, 62000, 62300, 0.5) for i in range(48)])
        for k in ((2014, 12), (2015, 1)):
            write_atomic(raw_path("INSTR5", k[0], k[1], td), flat)
        write_atomic(raw_path("INSTR5", 2015, 2, td), ok_m)
        write_atomic(raw_path("INSTR5", 2015, 3, td), flat)
        write_atomic(raw_path("INSTR5", 2015, 4, td), ok_m)
        f5 = market_facts("M5", w["M5"], td, (2015, 5))
        check(f5["first_traded"] == (2015, 2) and f5["last_traded"] == (2015, 4) and f5["placeholders_before"] == 2 and f5["holes"] == [(2015, 3)] and f5["missing"] == [(2015, 5)],
              "market_facts: the first and last traded month, placeholders before the first, a hole after it, the month still missing")
        check(f5["range_on_disk"] == 4 and f5["range_months"] == 5 and f5["traded_bars"] == 96 and not f5["out_of_band"] and f5["lo"] == 62.0 and f5["hi"] == 62.3, "market_facts: counts, bars and the price range of the traded bars")
        for _ in range(2):
            note_gone(td, "INSTR5", 2014, 11)
            note_gone(td, "INSTR5", 2014, 10)
            note_gone(td, "INSTR5", 2015, 5)
        fa = market_facts("M5", w["M5"], td, (2015, 5))
        check(fa["absent_before"] == 2 and fa["placeholders_before"] == 2 and fa["absent_holes"] == [(2015, 5)] and fa["holes"] == [(2015, 3), (2015, 5)] and fa["missing"] == [] and fa["range_on_disk"] == 5,
              "market_facts: absent months are counted apart from placeholders, before the first traded month and as holes after it, and they are not 'missing'")
        check("absent before 2" in status_lines(w, td, (2015, 5))[0] and "(absent 1)" in status_lines(w, td, (2015, 5))[0], "status_lines: absent months are shown")
        rr = render_report(w, td, dt.datetime(2026, 10, 11, 12, 0), (2015, 5))
        check("нет файла" in rr and "нет файла у фида: 1" in rr, "render_report: absent months are shown")
        mb = build("M5", w["M5"], td, dt.datetime(2026, 10, 11, 12, 0))
        check(mb["absent_months"] == [[2014, 10], [2014, 11], [2015, 5]] and mb["months"] == 5 and mb["rows"] == 102, "build: absent months have no rows, are listed in the meta and are not counted as months")
        os.remove(absent_path(td))
        check("missing 3" in status_lines(w, td, (2015, 7))[0] and "holes 1 (absent 0)" in status_lines(w, td, (2015, 7))[0], "status_lines: the missing months are counted apart from the holes")
        write_atomic(raw_path("INSTR5", 2015, 7, td), b"garbage")
        fbad = market_facts("M5", w["M5"], td, (2015, 7))
        check(fbad["bad_files"] == [(2015, 7)] and "bad files 1" in status_lines(w, td, (2015, 7))[0] and "НЕ РАЗБИРАЮТСЯ файлы: 2015-07" in render_report(w, td, dt.datetime(2026, 10, 11, 12, 0), (2015, 7)),
              "market_facts: a raw file that does not decode is named in the facts, the status and the report")
        os.remove(raw_path("INSTR5", 2015, 7, td))
        check(fmt_month(None) == "-" and fmt_month((2015, 3)) == "2015-03", "fmt_month: a missing month is '-'")
        wl = {"M5": ("INSTR5", 100, (2015, 1), (50.0, 70.0))}
        check(market_facts("M5", wl["M5"], td, (2015, 5))["out_of_band"], "market_facts: a wrong divisor (100 instead of 1000) lands outside the band")
        wl2 = {"M5": ("INSTR5", 1000, (2015, 1), (50.0, 62.2))}
        check(market_facts("M5", wl2["M5"], td, (2015, 5))["out_of_band"], "market_facts: a high above the band is out of band")
        wl3 = {"M5": ("INSTR5", 1000, (2015, 1), (62.1, 70.0))}
        check(market_facts("M5", wl3["M5"], td, (2015, 5))["out_of_band"], "market_facts: a low below the band is out of band")
        wedge = {"M5": ("INSTR5", 1000, (2015, 1), (62.0, 62.3))}
        check(not market_facts("M5", wedge["M5"], td, (2015, 5))["out_of_band"], "market_facts: a price exactly on the edge of the band is inside it")
        lines = status_lines(w, td, (2015, 5))
        check(len(lines) == 1 and "4 of   5" in lines[0] and "2015-02 .. 2015-04" in lines[0] and "missing 1" in lines[0] and "band ok" in lines[0], "status_lines: one line per market with the range, the traded span and what is missing")
        rep = render_report(w, td, dt.datetime(2026, 10, 11, 12, 0), (2015, 5))
        check("11.10.2026 12:00" in rep and "INSTR5" in rep and "НЕ СКАЧАНО (1): 2015-05" in rep and "дыры" in rep and "2015-03" in rep, "render_report: the stamp, the instrument, the missing month and the hole are named")
        check(not re.search(r"[\u2212\u00d7\u2248\u2264\u2265\u00b1]", rep + "\n".join(lines)), "the report carries no unicode math glyph")
        meta = build("M5", w["M5"], td, dt.datetime(2026, 10, 11, 12, 0))
        import pandas as pd
        df = pd.read_parquet(os.path.join(td, "bars", "M5_H1.parquet"))
        check(len(df) == 102 and meta["rows"] == 102, "build: every record of every month is a row (3 placeholder months of 2 records and 2 months of 48)")
        check(list(df.columns) == ["time", "open", "high", "low", "close", "volume", "traded"] and str(df["time"].dtype) == "int64" and str(df["traded"].dtype) == "bool", "build: the columns and their types")
        check(int(df["traded"].sum()) == 96 and meta["traded_rows"] == 96 and meta["rows"] == len(df) and meta["months"] == 5 and df["time"].is_monotonic_increasing, "build: traded rows, the meta, sorted by time")
        check(meta["first_traded_utc"] == month_start(2015, 2) and meta["last_traded_utc"] == month_start(2015, 4) + 47 * 3600 and meta["divisor"] == 1000 and meta["side"] == "BID", "build: the first and last traded hour in UTC, the divisor and the side")
        check(abs(float(df.loc[df["traded"], "open"].iloc[0]) - 62.178) < 1e-12 and abs(float(df.loc[df["traded"], "close"].iloc[0]) - 62.1) < 1e-12, "build: prices are the integers over the divisor")
        d1 = raw_digest("INSTR5", td)
        write_atomic(raw_path("INSTR5", 2015, 4, td), body([(3600 * i, 62178, 62100, 62000, 62301, 0.5) for i in range(48)]))
        check(raw_digest("INSTR5", td) != d1 and len(d1) == 64 and meta["raw_sha256"] == d1, "raw_digest: a changed body changes the digest, and the build records it")
        write_atomic(raw_path("INSTR5", 2015, 4, td), ok_m)
        d2 = raw_digest("INSTR5", td)
        os.replace(raw_path("INSTR5", 2015, 4, td), raw_path("INSTR5", 2015, 9, td))
        check(raw_digest("INSTR5", td) != d2, "raw_digest: the file names are part of the digest (the same bodies under other months are another history)")
        d3 = raw_digest("INSTR5", td)
        write_atomic(os.path.join(td, "raw", "INSTR5", "readme.txt"), b"not a month")
        check(raw_digest("INSTR5", td) == d3, "raw_digest: files that are not months are not part of it")
        wp = os.path.join(td, "wa", "f.bin")
        write_atomic(wp, b"first")
        write_atomic(wp, b"second")
        with open(wp, "rb") as f:
            check(f.read() == b"second" and not os.path.exists(wp + ".tmp"), "write_atomic: a second write replaces the file")
        try:
            write_atomic(wp, None)
        except TypeError:
            pass
        with open(wp, "rb") as f:
            check(f.read() == b"second", "write_atomic: a write that fails half way leaves the old file whole")
        zv = body([(0, 1000, 1000, 1000, 1000, 0.0), (3600, 1000, 1010, 995, 1020, 0.0), (7200, 1010, 1010, 1010, 1010, 1.0), (10800, 1010, 1010, 1010, 1010, 0.0)])
        write_atomic(raw_path("INSTR14", 2015, 3, td), zv)
        mz = build("M14", ("INSTR14", 1000, (2015, 3), (0.0, 1e9)), td, dt.datetime(2026, 10, 11, 12, 0))
        dz = pd.read_parquet(os.path.join(td, "bars", "M14_H1.parquet"))
        check(mz["traded_rows"] == 2 and list(dz["traded"]) == [False, True, True, False], "build: a bar with zero volume that moved is traded (US500 has such bars), a flat bar with volume is traded, a flat bar without is not")

    # --- the comparison with ticks-built bars
    candles = [(1000 * 3600, 1.1, 1.2, 1.0, 1.15, 5.0), (1001 * 3600, 1.15, 1.15, 1.15, 1.15, 0.0), (1002 * 3600, 1.15, 1.3, 1.1, 1.2, 4.0)]
    rates = {1000 * 3600 + 7200: (1.1, 1.2, 1.0, 1.15), 1002 * 3600 + 7200: (1.15, 1.3, 1.1, 1.25)}
    cm = compare_bars(candles, rates, lambda t: 2)
    check(cm["traded"] == 2 and cm["missing"] == 0 and cm["matched"] == 1 and abs(cm["max_diff"] - 0.05) < 1e-9 and cm["missing_at"] == [],
          "compare_bars: fillers are skipped, a bar that differs by more than the tolerance is not matched, the worst difference is reported")
    cm = compare_bars(candles, rates, lambda t: 3)
    check(cm["missing"] == 2 and cm["matched"] == 0 and cm["traded"] == 2 and cm["missing_at"] == [1000 * 3600, 1002 * 3600], "compare_bars: a wrong broker offset finds no bar at all, and names the hours")
    seen = []
    compare_bars([(1425168000 + 3600, 1.0, 1.0, 1.0, 1.0, 1.0)], {}, lambda t: seen.append(t) or 2)
    check(seen == [dt.datetime(2015, 3, 1, 1, 0)], "compare_bars: the offset function is given the naive UTC time of the bar")
    exact = {1000 * 3600 + 7200: (1.1, 1.2, 1.0, 1.15), 1002 * 3600 + 7200: (1.15, 1.3, 1.1, 1.2)}
    check(compare_bars(candles, {k: (a + 0.00001, b, c, d) for k, (a, b, c, d) in exact.items()}, lambda t: 2)["matched"] == 2 and
          compare_bars(candles, {k: (a + 0.00002, b, c, d) for k, (a, b, c, d) in exact.items()}, lambda t: 2)["matched"] == 0 and
          compare_bars(candles, {k: (a + 0.00002, b, c, d) for k, (a, b, c, d) in exact.items()}, lambda t: 2, tol=3e-5)["matched"] == 2 and
          compare_bars(candles, exact, lambda t: 2)["matched"] == 2, "compare_bars: the default tolerance is 1.5 points of five digits, and it can be given")
    edge_c = [(5000 * 3600, 1.0, 1.0, 1.0, 1.0, 1.0)]
    check(compare_bars(edge_c, {5000 * 3600 + 7200: (1.5, 1.0, 1.0, 1.0)}, lambda t: 2, tol=0.5)["matched"] == 1 and compare_bars(edge_c, {5000 * 3600 + 7200: (1.5, 1.0, 1.0, 1.0)}, lambda t: 2, tol=0.25)["matched"] == 0,
          "compare_bars: a difference exactly equal to the tolerance matches")
    first_big = {1000 * 3600 + 7200: (1.1, 1.2, 1.0, 1.25), 1002 * 3600 + 7200: (1.15, 1.3, 1.1, 1.2)}
    check(abs(compare_bars(candles, first_big, lambda t: 2)["max_diff"] - 0.1) < 1e-9, "compare_bars: the worst difference is kept when it comes first")
    check(compare_bars(candles, {k: (a, b + 0.00002, c, d) for k, (a, b, c, d) in exact.items()}, lambda t: 2)["matched"] == 0 and compare_bars(candles, {k: (a, b, c + 0.00002, d) for k, (a, b, c, d) in exact.items()}, lambda t: 2)["matched"] == 0
          and compare_bars(candles, {k: (a, b, c, d + 0.00002) for k, (a, b, c, d) in exact.items()}, lambda t: 2)["matched"] == 0, "compare_bars: every one of the four prices is compared")
    import fetch_dukascopy_ticks as fetch
    check(fetch.broker_offset_hours(dt.datetime(2020, 1, 15, 12)) == 2 and fetch.broker_offset_hours(dt.datetime(2020, 7, 15, 12)) == 3, "the broker offset used to read the tick bars: +2 in winter, +3 in summer")

    # --- the lock
    class _NoRead:
        @staticmethod
        def pid_exists(pid):
            raise RuntimeError("cannot be read")
    real_psutil = sys.modules.get("psutil")
    sys.modules["psutil"] = _NoRead
    try:
        check(pid_alive(12345) is True, "pid_alive: a process that cannot be read counts as a holder")
    finally:
        if real_psutil is not None:
            sys.modules["psutil"] = real_psutil
        else:
            del sys.modules["psutil"]
    import subprocess
    pr = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    pd = subprocess.Popen([sys.executable, "-c", "pass"])
    pd.wait()
    try:
        check(pid_alive(os.getpid()) is True, "pid_alive: this process (its command line names the script) is a holder")
        check(pid_alive(pr.pid) is False, "pid_alive: a live process that is not this script is not a holder")
        check(pid_alive(pd.pid) is False, "pid_alive: a process that has exited is not a holder")
    finally:
        pr.kill()
        pr.wait()
    with tempfile.TemporaryDirectory() as td2:
        lp = os.path.join(td2, "sub", "x.lock")
        check(acquire(lp, pid=111, alive=lambda p: True), "acquire: a free lock is taken (and its directory made)")
        check(not acquire(lp, pid=222, alive=lambda p: True), "acquire: a live holder keeps the lock")
        took = acquire(lp, pid=333, alive=lambda p: False)
        with open(lp) as f:
            held = f.read()
        check(took and held == "333", "acquire: a dead holder's lock is replaced")
        release(lp, pid=999)
        check(os.path.exists(lp), "release: a pid that is not the holder removes nothing")
        release(lp, pid=333)
        check(not os.path.exists(lp), "release: the holder removes it")
        with open(lp, "w") as f:
            f.write("garbage")
        check(acquire(lp, pid=444, alive=lambda p: True), "acquire: a lock file without a pid is no holder")
        release(lp, pid=444)
        release(lp, pid=444)

    # --- the ASK side
    check(split_feed("BRENTCMDUSD") == ("BRENTCMDUSD", "BID") and split_feed("BRENTCMDUSD_ASK") == ("BRENTCMDUSD", "ASK") and split_feed("X_ASKY") == ("X_ASKY", "BID") and split_feed("ASK") == ("ASK", "BID")
          and split_feed("A_ASK_B") == ("A_ASK_B", "BID") and split_feed("_ASK") == ("", "ASK"), "split_feed: the ASK side is the suffix at the END of the storage name, everything else is the BID side")
    check(feed_path("XAUUSD_ASK", 2012, 3) == "/datafeed/XAUUSD/2012/02/ASK_candles_hour_1.bi5" and feed_path("XAUUSD", 2012, 3) == "/datafeed/XAUUSD/2012/02/BID_candles_hour_1.bi5",
          "feed_path: the ASK storage name asks the ASK file of the INSTRUMENT (without the suffix), month zero-based")
    check(ASK_SUFFIX == "_ASK" and ACCEPTED_BP == {"DE40": 1.5, "US500": 1.5, "XAUUSD": 2.0, "BRENT": 6.0}, "the ASK suffix and the costs the sieve accepted")
    check(plan((2015, 1), {}, (2015, 6), False, only={(2015, 2), (2015, 4)}) == [(2015, 2), (2015, 4)] and plan((2015, 1), {}, (2015, 6), False, only=set()) == []
          and plan((2015, 1), {(2015, 2): tr}, (2015, 6), False, only={(2015, 2), (2015, 4), (2016, 1)}) == [(2015, 4)] and plan((2015, 1), {}, (2015, 3), False, only=None) == [(2015, 1), (2015, 2), (2015, 3)],
          "plan: with `only` the main range is limited to those months (a month on disk is not asked, a month outside the range is not added), an empty set asks nothing, None is the whole range")
    check(plan((2015, 1), {}, (2015, 2), True, only={(2015, 1)}) == [(2014, 10), (2014, 11), (2014, 12), (2015, 1)], "plan: the backward scan is independent of `only` (the BID side uses it, the ASK side switches it off)")
    mkab = {"A": ("FA", 1000, (2015, 1), (0.0, 1e9)), "B": ("FB", 1000, (2015, 1), (0.0, 1e9))}
    with tempfile.TemporaryDirectory() as tdk:
        check(keys_to_ask(mkab, tdk, (2015, 3), None, False, {"A": {(2015, 2)}}) == [("A", "FA", 1000, 2015, 2)], "keys_to_ask: with `only` a market that is not in it has nothing to ask")
        check(keys_to_ask(mkab, tdk, (2015, 3), None, False, {}) == [], "keys_to_ask: an empty `only` asks nothing at all")
        check(len(keys_to_ask(mkab, tdk, (2015, 3), None, False, None)) == 6, "keys_to_ask: no `only` is the whole range of every market")
        check(keys_to_ask(mkab, tdk, (2015, 3), (2015, 3), False, {"A": {(2015, 1), (2015, 3)}}) == [("A", "FA", 1000, 2015, 3)], "keys_to_ask: the override of the first month still applies inside `only`")
        check(keys_to_ask(mkab, tdk, (2015, 3), None, False, {"A": {(2014, 11), (2015, 2)}}) == [("A", "FA", 1000, 2014, 11), ("A", "FA", 1000, 2015, 2)],
              "keys_to_ask: a month of `only` before the table's first month is asked too (the BID side found it by its backward scan)")
        check(keys_to_ask(mkab, tdk, (2015, 3), (2015, 1), False, {"A": {(2014, 11), (2015, 2)}}) == [("A", "FA", 1000, 2015, 2)], "keys_to_ask: an explicit first month (a slice) still cuts the months before it")
        check(keys_to_ask(mkab, tdk, (2015, 3), None, False, {"A": {(2015, 2), (2015, 3)}}) == [("A", "FA", 1000, 2015, 2), ("A", "FA", 1000, 2015, 3)], "keys_to_ask: months of `only` after the table's first month change nothing")
        asked_ask = []
        rc = run({"M": ("INSTRX_ASK", 1000, (2015, 1), (0.0, 1e9))}, tdk, (2015, 6), None, False, passes=2, pause=1.0, get_fn=lambda pth: asked_ask.append(pth) or (200, good), workers=1, rate=1000.0, sleep=nap, retries=1,
                  backoff=0.0, log=lambda s: None, shuffle=False, only={"M": {(2015, 2), (2015, 4)}})
        check(rc == 0 and asked_ask == ["/datafeed/INSTRX/2015/01/ASK_candles_hour_1.bi5", "/datafeed/INSTRX/2015/03/ASK_candles_hour_1.bi5"] and sorted(on_disk("INSTRX_ASK", 1000, tdk)[0]) == [(2015, 2), (2015, 4)]
              and os.path.exists(raw_path("INSTRX_ASK", 2015, 2, tdk)) and not os.path.exists(os.path.join(tdk, "raw", "INSTRX")),
              "run: the ASK side asks only the months of `only`, the ASK files of the instrument, and stores them under the ASK storage name")
        rc = run({"M": ("INSTRY_ASK", 1000, (2015, 1), (0.0, 1e9))}, tdk, (2015, 6), None, False, passes=1, pause=1.0, get_fn=lambda pth: (200, good), workers=1, rate=1000.0, sleep=nap, retries=1, backoff=0.0,
                 log=lambda s: None, shuffle=False, only={"M": {(2015, 3)}})
        check(rc == 0, "run: the last pass completes the ASK months - exit 0 (the months outside `only` are not 'missing')")
        # the BID side: months with traded hours only
        write_atomic(raw_path("F1", 2015, 2, tdk), good)
        write_atomic(raw_path("F1", 2015, 3, tdk), flat)
        write_atomic(raw_path("F1", 2015, 4, tdk), good)
        note_gone(tdk, "F1", 2015, 5)
        note_gone(tdk, "F1", 2015, 5)
        check(bid_months(("F1", 1000, (2015, 1), (0.0, 1e9)), tdk) == {(2015, 2), (2015, 4)}, "bid_months: the months with traded hours (not placeholders, not absent months)")
        # expected months in the facts and the status
        mf = market_facts("M", ("F1", 1000, (2015, 1), (0.0, 1e9)), tdk, (2015, 6), {(2015, 2), (2015, 3), (2015, 7)})
        check(mf["range_months"] == 3 and mf["range_on_disk"] == 2 and mf["missing"] == [(2015, 7)], "market_facts: against `expected` the range is those months, the months on disk among them, and the missing ones")
        check(market_facts("M", ("F1", 1000, (2015, 1), (0.0, 1e9)), tdk, (2015, 6), set())["range_months"] == 0 and market_facts("M", ("F1", 1000, (2015, 1), (0.0, 1e9)), tdk, (2015, 6))["range_months"] == 6,
              "market_facts: an empty `expected` is an empty range, no `expected` is the declared range")
        sl = status_lines({"M": ("F1", 1000, (2015, 1), (0.0, 1e9)), "N": ("F9", 1000, (2015, 1), (0.0, 1e9))}, tdk, (2015, 6), {"M": {(2015, 2), (2015, 3), (2015, 7)}})
        check("2 of   3" in sl[0] and "missing 1" in sl[0] and "0 of   0" in sl[1], "status_lines: `expected` is per market, a market that is not in it has an empty range")
    check(ask_markets({"A": ("F", 1000, (2015, 1), (0.0, 1.0))}) == {"A": ("F_ASK", 1000, (2015, 1), (0.0, 1.0))} and set(ask_markets(MARKETS)) == set(MARKETS)
          and all(v[0] == MARKETS[k][0] + "_ASK" and v[1:] == MARKETS[k][1:] for k, v in ask_markets(MARKETS).items()), "ask_markets: the same table with the ASK storage name")

    # --- the spread table
    import pandas as pd
    t0 = 1609444800                                                  # 2020-12-31 20:00 UTC
    bid_f = pd.DataFrame({"time": [t0, t0 + 3600, t0 + 7200, t0 + 10800, t0 + 14400, t0 + 18000], "close": [100.0, 100.0, 100.0, 100.0, 200.0, 200.0], "traded": [True, True, True, False, True, True]})
    ask_f = pd.DataFrame({"time": [t0, t0 + 3600, t0 + 7200, t0 + 10800, t0 + 14400], "close": [100.1, 100.2, 99.9, 101.0, 200.6], "traded": [True, True, True, True, True]})
    st = spread_table(bid_f, ask_f)
    check(st["n"] == 4 and abs(st["neg_share"] - 0.25) < 1e-12 and abs(st["median_abs"] - 0.15) < 1e-9 and abs(st["median_bp"] - 15.0) < 1e-6 and abs(st["p90_bp"] - 27.0) < 1e-6,
          "spread_table: only the hours traded on BOTH sides, the closing ASK minus the closing BID, basis points of the BID close, the share of negative spreads, the median and the 90th percentile")
    check(sorted(st["by_year"]) == [2020, 2021] and st["by_year"][2020]["n"] == 3 and abs(st["by_year"][2020]["median_bp"] - 10.0) < 1e-6 and abs(st["by_year"][2020]["median_abs"] - 0.1) < 1e-9
          and st["by_year"][2021]["n"] == 1 and abs(st["by_year"][2021]["median_bp"] - 30.0) < 1e-6 and abs(st["by_year"][2021]["median_abs"] - 0.6) < 1e-9, "spread_table: the median by calendar year (UTC) with its hours")
    bz = pd.DataFrame({"time": [t0, t0 + 3600], "close": [50.0, 50.0], "traded": [True, True]})
    az = pd.DataFrame({"time": [t0, t0 + 3600], "close": [50.0, 49.5], "traded": [True, True]})
    sz = spread_table(bz, az)
    check(sz["n"] == 2 and abs(sz["neg_share"] - 0.5) < 1e-12 and abs(sz["median_bp"] - (-50.0)) < 1e-6, "spread_table: a zero spread is not negative, a negative one is")
    check(abs(sz["zero_share"] - 0.5) < 1e-12 and abs(sz["by_year"][2020]["zero_share"] - 0.5) < 1e-12 and st["zero_share"] == 0.0 and st["by_year"][2020]["zero_share"] == 0.0 and st["by_year"][2021]["zero_share"] == 0.0,
          "spread_table: the share of hours with a zero spread, overall and by year")
    empty_t = {"n": 0, "neg_share": None, "median_abs": None, "median_bp": None, "p90_bp": None, "by_year": {}, "zero_share": None, "close_n": 0, "close_median_bp": None, "close_p90_bp": None,
               "info_years": [], "info_n": 0, "info_median_bp": None, "info_p90_bp": None, "info_close_n": 0, "info_close_median_bp": None, "info_close_p90_bp": None}
    check(spread_table(bid_f, ask_f.assign(traded=False), lambda d: 2) == empty_t and spread_table(bid_f, ask_f.assign(time=ask_f["time"] + 1))["n"] == 0,
          "spread_table: no common traded hours is an empty table, a shifted hour is not a common one")
    # the spread of the last traded hour of the broker's day
    dd = 1614589200                                                  # 2021-03-01 09:00 UTC
    bid_d = pd.DataFrame({"time": [dd - 3600, dd, dd + 3600, dd + 86400, dd + 86400 + 3600, dd + 172800], "close": [100.0] * 6, "traded": [True] * 6})
    ask_d = pd.DataFrame({"time": [dd - 3600, dd, dd + 3600, dd + 86400, dd + 86400 + 3600, dd + 172800], "close": [100.1, 100.2, 100.3, 100.1, 100.4, 100.05], "traded": [True] * 6})
    sd = spread_table(bid_d, ask_d, lambda d: 2, min_hours=2)
    check(sd["n"] == 6 and abs(sd["median_bp"] - 15.0) < 1e-6 and sd["close_n"] == 2 and abs(sd["close_median_bp"] - 35.0) < 1e-6 and abs(sd["close_p90_bp"] - 39.0) < 1e-6,
          "spread_table: the last traded hour of each broker day with at least min_hours hours (a day with one hour is not counted): the median and the 90th percentile of its spread, the days")
    check(abs(spread_table(bid_d, ask_d, lambda d: 2, min_hours=1)["close_median_bp"] - 30.0) < 1e-6 and spread_table(bid_d, ask_d, lambda d: 2, min_hours=1)["close_n"] == 3 and spread_table(bid_d, ask_d, lambda d: 2, min_hours=3)["close_n"] == 1
          and spread_table(bid_d, ask_d, lambda d: 2, min_hours=4)["close_n"] == 0 and spread_table(bid_d, ask_d, lambda d: 2, min_hours=4)["close_median_bp"] is None,
          "spread_table: a day counts with exactly min_hours hours, and no day is an empty close statistic")
    check(spread_table(bid_d, ask_d, min_hours=2)["close_n"] == 0 and spread_table(bid_d, ask_d, min_hours=2)["close_median_bp"] is None, "spread_table: without the broker's offset there is no close statistic")
    bid_e = pd.DataFrame({"time": [dd + 43200, dd + 46800], "close": [100.0, 100.0], "traded": [True, True]})       # 21:00 and 22:00 UTC of 2021-03-01
    ask_e = pd.DataFrame({"time": [dd + 43200, dd + 46800], "close": [100.1, 100.3], "traded": [True, True]})
    check(spread_table(bid_e, ask_e, lambda d: 2, min_hours=1)["close_n"] == 2 and spread_table(bid_e, ask_e, lambda d: 0, min_hours=1)["close_n"] == 1
          and abs(spread_table(bid_e, ask_e, lambda d: 0, min_hours=1)["close_median_bp"] - 30.0) < 1e-6, "spread_table: the broker's offset moves the late hours into the next day, and the last hour of a day is the latest by time")
    rev = spread_table(bid_e.iloc[::-1].reset_index(drop=True), ask_e.iloc[::-1].reset_index(drop=True), lambda d: 0, min_hours=1)
    check(abs(rev["close_median_bp"] - 30.0) < 1e-6 and rev["close_n"] == 1, "spread_table: the rows may come in any order, the last hour of a day is the latest by time")
    check(last_hour_stats([1, 2], [1.0, 2.0], None) == (0, None, None) and last_hour_stats([], [], lambda d: 2) == (0, None, None), "last_hour_stats: no offset or no hours is no statistic")
    # the informative years: a year in which ASK equals BID in half of the hours or more is not one
    h19, h20 = 1559552400, 1591002000                                # 2019-06-03 09:00 UTC and 2020-06-01 09:00 UTC
    bid_i = pd.DataFrame({"time": [h19 + 3600 * k for k in range(4)] + [h20 + 3600 * k for k in range(4)], "close": [100.0] * 8, "traded": [True] * 8})
    ask_i = pd.DataFrame({"time": bid_i["time"], "close": [100.0] * 4 + [100.2] * 4, "traded": [True] * 8})
    si = spread_table(bid_i, ask_i, lambda d: 0, min_hours=2)
    check(si["info_years"] == [2020] and si["info_n"] == 4 and abs(si["info_median_bp"] - 20.0) < 1e-6 and abs(si["info_p90_bp"] - 20.0) < 1e-6 and abs(si["median_bp"] - 10.0) < 1e-6 and abs(si["zero_share"] - 0.5) < 1e-12
          and si["by_year"][2019]["zero_share"] == 1.0 and si["by_year"][2020]["zero_share"] == 0.0, "spread_table: the informative years are those with fewer than ZERO_YEAR of zero-spread hours; the statistics over them are apart from the statistics over all hours")
    check(si["close_n"] == 2 and abs(si["close_median_bp"] - 10.0) < 1e-6 and si["info_close_n"] == 1 and abs(si["info_close_median_bp"] - 20.0) < 1e-6 and abs(si["info_close_p90_bp"] - 20.0) < 1e-6,
          "spread_table: the closing-hour statistic over all days and over the days of the informative years")
    ask_p = pd.DataFrame({"time": bid_i["time"], "close": [100.0, 100.0, 100.0, 101.0] + [100.2] * 4, "traded": [True] * 8})          # a 100 bp spike in the year with no information
    sp = spread_table(bid_i, ask_p, lambda d: 0, min_hours=2)
    check(sp["info_years"] == [2020] and abs(sp["p90_bp"] - 44.0) < 1e-6 and abs(sp["info_p90_bp"] - 20.0) < 1e-6 and abs(sp["info_median_bp"] - 20.0) < 1e-6,
          "spread_table: the 90th percentile of the informative years is taken over their hours alone (a spike in a year with no information moves the all-hours percentile, not this one)")
    bid_h =pd.DataFrame({"time": [h19, h19 + 3600], "close": [100.0, 100.0], "traded": [True, True]})
    ask_h = pd.DataFrame({"time": [h19, h19 + 3600], "close": [100.0, 100.2], "traded": [True, True]})
    sh = spread_table(bid_h, ask_h, lambda d: 0, min_hours=1)
    check(sh["info_years"] == [] and sh["info_n"] == 0 and sh["info_median_bp"] is None and sh["info_p90_bp"] is None and sh["info_close_n"] == 0 and sh["info_close_median_bp"] is None,
          "spread_table: a year with exactly half of the hours at zero spread is not informative, and no informative year is an empty statistic")
    bid_u = pd.DataFrame({"time": [h19 + 3600 * k for k in range(100)], "close": [100.0] * 100, "traded": [True] * 100})
    ask_u = pd.DataFrame({"time": bid_u["time"], "close": [100.0] * 49 + [100.2] * 51, "traded": [True] * 100})
    su = spread_table(bid_u, ask_u)
    check(su["info_years"] == [2019] and su["info_n"] == 100 and abs(su["info_median_bp"] - 20.0) < 1e-6, "spread_table: a year with 49 percent of the hours at zero spread is informative")
    # the report
    t_ok = {"n": 1000, "neg_share": 0.01, "median_abs": 0.45, "median_bp": 2.2, "p90_bp": 3.2,
            "by_year": {2015: {"n": 1000, "median_bp": 2.2, "median_abs": 0.45, "zero_share": 0.0}, 2016: {"n": 5, "median_bp": 1.9, "median_abs": 0.4, "zero_share": 0.6}},
            "zero_share": 0.0, "close_n": 250, "close_median_bp": 3.5, "close_p90_bp": 6.0, "info_years": [2015], "info_n": 995, "info_median_bp": 2.4, "info_p90_bp": 3.3, "info_close_n": 240, "info_close_median_bp": 3.6, "info_close_p90_bp": 6.1}
    t_empty = dict(empty_t)
    rs = render_spreads({"US500": t_ok, "XAUUSD": dict(t_ok, info_close_median_bp=None, info_close_n=0, info_median_bp=1.0), "BRENT": dict(t_ok, median_bp=9.0, info_median_bp=9.0, info_close_median_bp=6.0), "JP225": t_ok,
                         "DE40": dict(t_ok, info_close_median_bp=1.4), "ZZZ": t_empty}, dt.datetime(2026, 10, 11, 12, 0))
    check("11.10.2026 12:00" in rs and "1.5 (измерено выше)" in rs and "2.0 (измерено не выше)" in rs and "6.0 (измерено не выше)" in rs and "1.5 (измерено не выше)" in rs and re.search(r"JP225 .* -\n", rs)
          and "ZZZ     нет общих торговых часов двух сторон\n" in rs and "US500   2015:2.2  2016:1.9" in rs and rs.count("ZZZ") == 1 and "годы с данными" in rs and "закрытие суток" in rs
          and re.search(r"US500 +1000 +1\.00% +2\.20 +2\.40 +3\.60 +240 +1\.5 \(измерено выше\)", rs)
          and "(ASK = BID, о спреде этих лет данных нет): US500: 2016; XAUUSD: 2016; BRENT: 2016; JP225: 2016; DE40: 2016\n" in rs,
          "render_spreads: the stamp, the columns, the measured closing-hour median of the informative years against the accepted cost (strictly higher is 'выше'), '-' for a market with no accepted cost, the empty market, the median by year, the years with no information")
    rs_fb = render_spreads({"US500": dict(t_ok, info_close_median_bp=None, info_median_bp=None, median_bp=1.0), "DE40": dict(t_ok, info_close_median_bp=None, info_median_bp=1.4, median_bp=9.0)}, dt.datetime(2026, 10, 11, 12, 0))
    check(re.search(r"US500 .* 1\.5 \(измерено не выше\)", rs_fb) and re.search(r"DE40 .* 1\.5 \(измерено не выше\)", rs_fb), "render_spreads: without the closing-hour median the comparison falls back to the median of the informative years, then to the median of all hours")
    check(not any(chr(c) in rs for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)), "the spread report carries no unicode math glyph")
    rs_no = render_spreads({"US500": dict(t_ok, by_year={2015: {"n": 5, "median_bp": 2.0, "median_abs": 0.1, "zero_share": 0.49}})}, dt.datetime(2026, 10, 11, 12, 0))
    rs_eq = render_spreads({"US500": dict(t_ok, by_year={2015: {"n": 5, "median_bp": 2.0, "median_abs": 0.1, "zero_share": 0.5}})}, dt.datetime(2026, 10, 11, 12, 0))
    check(rs_no.endswith("данных нет): нет\n") and rs_eq.endswith("данных нет): US500: 2015\n") and ZERO_YEAR == 0.5, "render_spreads: a year with half of the hours at zero spread is named (exactly half counts), a year just under is not")

    # --- fetch_cli: the lock, the backward scan only on the BID side, the ASK side limited to its months
    import argparse as _ap
    import contextlib
    contextlib_redirect = contextlib.redirect_stdout
    with tempfile.TemporaryDirectory() as tdf:
        lockf = os.path.join(tdf, "lock", "x.lock")
        mkf = {"M": ("INSTRZ", 1000, (2015, 2), (0.0, 1e9))}
        asked_b = []
        ns = _ap.Namespace(cache=tdf, first="", no_boundary=False, side="BID", passes=1)
        rc = fetch_cli(ns, mkf, None, (2015, 2), get_fn=lambda pth: asked_b.append(pth) or ((200, good) if "/2015/01/" in pth else (200, flat)), lock=lockf, log=lambda s: None)
        check(rc == 0 and len(asked_b) == 1 + BOUNDARY_STOP and "BID_candles" in asked_b[0] and not os.path.exists(lockf), "fetch_cli: the BID side walks back from the first month (the month and the months before it), and releases the lock")
        asked_a = []
        mka = {"M": ("INSTRZ_ASK", 1000, (2015, 1), (0.0, 1e9))}
        nsa = _ap.Namespace(cache=tdf, first="", no_boundary=False, side="ASK", passes=1)
        rc = fetch_cli(nsa, mka, {"M": {(2015, 2)}}, (2015, 4), get_fn=lambda pth: asked_a.append(pth) or (200, good), lock=lockf, log=lambda s: None)
        check(rc == 0 and asked_a == ["/datafeed/INSTRZ/2015/01/ASK_candles_hour_1.bi5"], "fetch_cli: the ASK side never walks back (only its months are asked) even without --no-boundary")
        asked_c = []
        nsc = _ap.Namespace(cache=tdf, first="", no_boundary=True, side="BID", passes=1)
        rc = fetch_cli(nsc, {"M": ("INSTRW", 1000, (2015, 2), (0.0, 1e9))}, None, (2015, 2), get_fn=lambda pth: asked_c.append(pth) or (200, good), lock=lockf, log=lambda s: None)
        check(rc == 0 and len(asked_c) == 1, "fetch_cli: --no-boundary on the BID side asks the declared months only")
        seq_p = [(503, b"")] * RETRIES + [(200, good)]
        nsp = _ap.Namespace(cache=tdf, first="", no_boundary=True, side="BID", passes=3)
        rc = fetch_cli(nsp, {"M": ("INSTRP", 1000, (2015, 2), (0.0, 1e9))}, None, (2015, 2), get_fn=scripted_of(seq_p), lock=lockf, log=lambda s: None, sleep=nap)
        check(rc == 0 and sorted(on_disk("INSTRP", 1000, tdf)[0]) == [(2015, 2)], "fetch_cli: the number of passes of the command line reaches the run (a pass that failed every attempt is repeated)")
        asked_d = []
        nsd = _ap.Namespace(cache=tdf, first="2015-03", no_boundary=True, side="BID", passes=1)
        rc = fetch_cli(nsd, {"M": ("INSTRV", 1000, (2015, 2), (0.0, 1e9))}, None, (2015, 3), get_fn=lambda pth: asked_d.append(pth) or (200, good), lock=lockf, log=lambda s: None)
        check(rc == 0 and asked_d == ["/datafeed/INSTRV/2015/02/BID_candles_hour_1.bi5"], "fetch_cli: --from overrides the declared first month and the end month limits the range")
        os.makedirs(os.path.dirname(lockf), exist_ok=True)
        with open(lockf, "w") as fl:
            fl.write(str(os.getpid()))
        out_l = io.StringIO()
        with contextlib_redirect(out_l):
            rc = fetch_cli(ns, mkf, None, (2015, 2), get_fn=lambda pth: (_ for _ in ()).throw(AssertionError("must not ask")), lock=lockf, log=lambda s: None)
        check(rc == 2 and "holds the lock" in out_l.getvalue() and os.path.exists(lockf), "fetch_cli: a live holder of the lock refuses the second copy and leaves the lock alone")
        os.remove(lockf)

    # --- the command line of the ASK side, on a temporary cache and with the report path redirected
    import contextlib
    with tempfile.TemporaryDirectory() as tdc:
        ask_good = body([(3600 * i, 62178, 62200, 62000, 62300, 0.5) for i in range(48)])
        for mo in (1, 2):
            write_atomic(raw_path("BRENTCMDUSD", 2015, mo, tdc), good)
            write_atomic(raw_path("BRENTCMDUSD_ASK", 2015, mo, tdc), ask_good)
        saved_report = SPREADS_REPORT
        globals()["SPREADS_REPORT"] = os.path.join(tdc, "spreads.txt")
        try:
            def cli(args):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc_ = main(args + ["--cache", tdc])
                return rc_, buf.getvalue()
            r1 = cli(["--build", "--markets", "BRENT"])
            r2 = cli(["--side", "ASK", "--build", "--markets", "BRENT"])
            check(r1[0] == 0 and r2[0] == 0 and os.path.exists(os.path.join(tdc, "bars", "BRENT_H1.parquet")) and os.path.exists(os.path.join(tdc, "bars", "BRENT_ASK_H1.parquet"))
                  and "96 traded" in r1[1] and "96 traded" in r2[1], "main --build: the BID side builds BRENT_H1.parquet, the ASK side builds BRENT_ASK_H1.parquet")
            with open(os.path.join(tdc, "bars", "BRENT_ASK_H1.meta.json"), encoding="utf-8") as fm:
                meta_ask = json.load(fm)
            with open(os.path.join(tdc, "bars", "BRENT_H1.meta.json"), encoding="utf-8") as fm:
                meta_bid = json.load(fm)
            check(meta_ask["side"] == "ASK" and meta_bid["side"] == "BID" and meta_ask["feed"] == "BRENTCMDUSD_ASK" and "ASK_candles_hour_1" in meta_ask["source"] and "BID_candles_hour_1" in meta_bid["source"],
                  "build: the meta carries the side and the file name of that side")
            r3 = cli(["--spreads", "--markets", "BRENT"])
            with open(globals()["SPREADS_REPORT"], encoding="utf-8") as fr:
                written = fr.read()
            check(r3[0] == 0 and "BRENT" in r3[1] and " 16.10 " in r3[1] and re.search(r"BRENT +96 +0\.00% +16\.10 +16\.10 +16\.10 +4 +6\.0 \(измерено выше\)", r3[1]) and written == r3[1] and "ASK<BID" in written, "main --spreads: the table of the two built sides, printed and written to the report path")
            r4 = cli(["--side", "ASK", "--status", "--markets", "BRENT"])
            r5 = cli(["--status", "--markets", "BRENT"])
            check(r4[0] == 0 and "BRENTCMDUSD_ASK" in r4[1] and "2 of   2" in r4[1] and r5[0] == 0 and "BRENTCMDUSD " in r5[1] and "BRENTCMDUSD_ASK" not in r5[1], "main --status: the ASK side is measured against the months of the BID side")
            asked_m = []
            lock_m = os.path.join(tdc, "main.lock")
            with contextlib.redirect_stdout(io.StringIO()):
                rm = main(["--side", "ASK", "--markets", "BRENT", "--passes", "1", "--cache", tdc], get_fn=lambda pth: asked_m.append(pth) or (200, ask_good), lock=lock_m, sleep=nap)
            check(rm == 0 and asked_m == [] and not os.path.exists(lock_m), "main: the fetching branch of the ASK side finds nothing to ask when every month of the BID side is on disk, and releases its lock")
            for mo in (1, 2):
                os.remove(raw_path("BRENTCMDUSD_ASK", 2015, mo, tdc))
            lock_seen = []
            with contextlib.redirect_stdout(io.StringIO()):
                rm = main(["--side", "ASK", "--markets", "BRENT", "--passes", "1", "--cache", tdc], get_fn=lambda pth: asked_m.append(pth) or lock_seen.append(os.path.exists(lock_m)) or (200, ask_good), lock=lock_m, sleep=nap)
            check(rm == 0 and lock_seen == [True, True] and not os.path.exists(lock_m), "main: the lock given to the fetching branch is held while it asks and released after")
            check(rm == 0 and sorted(asked_m) == ["/datafeed/BRENTCMDUSD/2015/00/ASK_candles_hour_1.bi5", "/datafeed/BRENTCMDUSD/2015/01/ASK_candles_hour_1.bi5"] and os.path.exists(raw_path("BRENTCMDUSD_ASK", 2015, 2, tdc)),
                  "main: the fetching branch of the ASK side asks exactly the months of the BID side (taken from its raw files) and stores them under the ASK name")
            r6 = cli(["--side", "ASK", "--report", "--markets", "BRENT"])
            r7 = cli(["--markets", "NOSUCH"])
            check(r6[0] == 1 and "--spreads" in r6[1] and r7[0] == 1 and "unknown market" in r7[1], "main: the ASK side has no BID report (it points to --spreads), an unknown market is refused")
        finally:
            globals()["SPREADS_REPORT"] = saved_report

    # --- the tables
    check(set(MARKETS) == {"BRENT", "WTI", "DE40", "JP225", "US30", "US500", "USTEC", "XAUUSD"} and all(v[1] == 1000 for v in MARKETS.values()), "MARKETS: oil, five indices and gold, every divisor 1000")
    check(all(lo < hi for (_f, _d, _s, (lo, hi)) in MARKETS.values()) and MARKETS["XAUUSD"][0] == "XAUUSD" and MARKETS["US500"][0] == "USA500IDXUSD" and MARKETS["WTI"][0] == "LIGHTCMDUSD"
          and MARKETS["DE40"][0] == "DEUIDXEUR" and MARKETS["JP225"][0] == "JPNIDXJPY" and MARKETS["US30"][0] == "USA30IDXUSD" and MARKETS["USTEC"][0] == "USATECHIDXUSD" and MARKETS["BRENT"][0] == "BRENTCMDUSD",
          "MARKETS: the names of the feed")
    check(MARKETS["XAUUSD"][2] == (2003, 5) and MARKETS["WTI"][2] == (2013, 1) and MARKETS["BRENT"][2] == (2011, 9) and END == (2022, 6) and BOUNDARY_STOP == 3, "the declared first months, the seam and the boundary rule")
    check(parse_month("2020-03") == (2020, 3) and parse_month("2020-12") == (2020, 12) and parse_month("1999-01") == (1999, 1), "parse_month: year-month, both ends of the months")
    try:
        parse_month("2020-00")
        check(False, "parse_month: month 0 must raise")
    except ValueError:
        pass
    import contextlib

    class Out:
        def __init__(self):
            self.w, self.f = [], 0

        def write(self, x):
            self.w.append(x)
            return len(x)

        def flush(self):
            self.f += 1
    out = Out()
    with contextlib.redirect_stdout(out):
        say("hello")
    check("".join(out.w) == "hello\n" and out.f >= 1, "say: prints the line and flushes it (a detached run must show its log at once)")
    check(MARKETS == {"BRENT": ("BRENTCMDUSD", 1000, (2011, 9), (5.0, 200.0)), "WTI": ("LIGHTCMDUSD", 1000, (2013, 1), (-50.0, 200.0)), "DE40": ("DEUIDXEUR", 1000, (2011, 9), (3000.0, 25000.0)),
                      "JP225": ("JPNIDXJPY", 1000, (2011, 9), (6000.0, 45000.0)), "US30": ("USA30IDXUSD", 1000, (2011, 9), (8000.0, 40000.0)), "US500": ("USA500IDXUSD", 1000, (2011, 9), (900.0, 6000.0)),
                      "USTEC": ("USATECHIDXUSD", 1000, (2011, 9), (1500.0, 20000.0)), "XAUUSD": ("XAUUSD", 1000, (2003, 5), (200.0, 3000.0))}, "MARKETS: the table as read off the first probe of 11.10.2026, whole")
    check(VALIDATION == {"EURUSD": ("EURUSD", 100000, (2020, 3), (0.5, 2.0))} and HOST == "datafeed.dukascopy.com" and REC.format == ">IIIIIf" and REC.size == 24, "the validation entry, the host and the record layout")
    check((WORKERS, RATE_PER_SEC, TIMEOUT, RETRIES, BACKOFF, PASSES, PASS_PAUSE, ABORT_AFTER, FLOOR, ABSENT_CONFIRM, BAD_SHARE) == (4, 2.0, 60.0, 4, 3.0, 12, 180.0, 12, (2000, 1), 2, 0.05), "the tunables of the run")
    try:
        parse_month("2020-13")
        check(False, "parse_month: month 13 must raise")
    except ValueError:
        pass
    if bad:
        print("duka_candles_fetch self-test: FAILED")
        for m in bad:
            if m:
                print("  -", m)
        return 1
    print("duka_candles_fetch self-test: OK")
    return 0


def fetch_cli(a, markets: dict, only, end: tuple, get_fn=None, lock: str = LOCK, log=say, sleep=time.sleep) -> int:
    """The fetching branch of the command line: one copy at a time under the lock; the backward scan for the start of the history only on the BID side (the ASK side asks for the months the BID side has)."""
    if not acquire(lock):
        print("another duka_candles_fetch holds the lock (%s)" % lock)
        return 2
    try:
        return run(markets, a.cache, end, parse_month(a.first) if a.first else None, (not a.no_boundary) and a.side == "BID", passes=a.passes, only=only, get_fn=get_fn, log=log, sleep=sleep)
    finally:
        release(lock)


def main(argv=None, get_fn=None, lock: str = LOCK, sleep=time.sleep) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--markets", default="", help="comma list of markets (default: all)")
    ap.add_argument("--from", dest="first", default="", help="first month YYYY-MM for every chosen market (a slice)")
    ap.add_argument("--end", default="", help="last month YYYY-MM (default 2022-06)")
    ap.add_argument("--no-boundary", action="store_true", help="do not walk back before the first month (a slice)")
    ap.add_argument("--passes", type=int, default=PASSES)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--report", action="store_true", help="write docs/reports/T577_duka_bars.txt")
    ap.add_argument("--verify-fx", nargs=2, metavar=("SYMBOL", "YYYY-MM"))
    ap.add_argument("--side", choices=("BID", "ASK"), default="BID", help="ASK: the same files of the ASK side, only for the months the BID side has traded hours")
    ap.add_argument("--spreads", action="store_true", help="write docs/reports/T577_duka_spreads.txt from the built BID and ASK parquet files")
    ap.add_argument("--cache", default=CACHE)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    names = [x.strip() for x in a.markets.split(",") if x.strip()] or list(MARKETS)
    unknown = [n for n in names if n not in MARKETS]
    if unknown:
        print("unknown market(s): %s; known: %s" % (", ".join(unknown), ", ".join(MARKETS)))
        return 1
    markets = {n: MARKETS[n] for n in names}
    end = parse_month(a.end) if a.end else END
    if a.spreads:
        import pandas as pd
        from fetch_dukascopy_ticks import broker_offset_hours as fetch_offset
        tables = {}
        for mk in markets:
            b = pd.read_parquet(os.path.join(a.cache, "bars", "%s_H1.parquet" % mk))
            k = pd.read_parquet(os.path.join(a.cache, "bars", "%s_ASK_H1.parquet" % mk))
            tables[mk] = spread_table(b, k, fetch_offset)
        text = render_spreads(tables, dt.datetime.now())
        with io.open(SPREADS_REPORT, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(text, end="")
        return 0
    only = None
    if a.side == "ASK":
        only = {mk: bid_months(spec, a.cache) for mk, spec in markets.items()}          # the months of the BID side, taken from its raw files
        markets = ask_markets(markets)
    if a.status:
        print("\n".join(status_lines(markets, a.cache, end, only)))
        return 0
    if a.build:
        for mk, spec in markets.items():
            meta = build(mk if a.side == "BID" else mk + "_ASK", spec, a.cache)
            print("%-7s %d rows, %d traded, %d months, sha %s" % (mk, meta["rows"], meta["traded_rows"], meta["months"], meta["raw_sha256"][:12]))
        return 0
    if a.report:
        if a.side == "ASK":
            print("the report of the ASK side is the spread table: use --spreads")
            return 1
        text = render_report(markets, a.cache, dt.datetime.now(), end)
        with io.open(REPORT, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(text, end="")
        return 0
    if a.verify_fx:
        sym = a.verify_fx[0].upper()
        if sym not in VALIDATION:
            print("no validation entry for %s; known: %s" % (sym, ", ".join(VALIDATION)))
            return 1
        y, m = parse_month(a.verify_fx[1])
        out = verify_fx(sym, y, m, a.cache)
        print(json.dumps(out, indent=1, ensure_ascii=True))
        return 0 if "error" not in out else 2
    return fetch_cli(a, markets, only, end, get_fn=get_fn, lock=lock, sleep=sleep)


if __name__ == "__main__":
    raise SystemExit(main())
