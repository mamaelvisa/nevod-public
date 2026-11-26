"""On-disk tick cache: fetch a (symbol, date_from, date_to) window from MT5
EXACTLY ONCE, then serve every subsequent request for the same window from
a local parquet file - no MT5 connection needed at all.

Why this exists (2026-07-06): the Python engine's whole point is to run
OFFLINE against tick data, independent of MT5, once that data is in hand -
MT5 is a data SOURCE, not a participant in the actual trial computation.
Before this module, loadtest/worker.py had every parallel worker fetch the
same window from MT5 independently, meaning N concurrent trials against the
same (symbol, window) meant N concurrent IPC calls into the SAME terminal
process - very likely a real contributor to the "ceiling well below raw
CPU count" the parallel-throughput benchmark found, conflating MT5-side
fetch contention with the engine's own compute-bound scaling. Loading from
a local file instead removes that shared bottleneck entirely, so a re-run
of the throughput benchmark against a cache instead of live MT5 measures
the engine's true parallel scaling.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from python_bridge import market_calendar

#: Where tapes live. Overridable by NEVOD_TICK_CACHE_DIR, and that override
#: is a SAFETY GATE, not a convenience (2026-09-22).
#:
#: A tape from a DIFFERENT source - Dukascopy, another broker's export -
#: carries the same symbol name as ours but a different spread, a different
#: tick density and a different server clock. Imported into this directory it
#: would overwrite the BrokerR tape that the whole corpus is measured on,
#: silently and irreversibly: import_csv_export() addresses an entry by
#: (symbol, date_from, date_to) and has no notion of provenance.
#:
#: So a foreign world gets its OWN directory, and the two never meet:
#:     NEVOD_TICK_CACHE_DIR=...\tick_cache_duka python -X utf8 <driver>
#: Measured 2026-09-22: Dukascopy's spread on the majors is 2.3x to 6x wider
#: than ours (EURUSD 0.20 pips against 0.20, USDCAD 1.20 against 0.20), so
#: the foreign tape is a WORST-CASE polygon, not a substitute.
_DEFAULT_CACHE_DIR = os.environ.get("NEVOD_TICK_CACHE_DIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "tick_cache")

# History-quality detector (2026-07-11, user request - MT5's Strategy
# Tester reports "History Quality %" for a pass; our cache had no
# equivalent, so a hole could silently shorten a window with nothing to
# show for it). Any tick-to-tick gap above this is suspicious; the routine
# Friday-close/Sunday-open weekly closure is recognized and excluded below
# rather than tuning the threshold around it.
_DEFAULT_GAP_THRESHOLD_MINUTES = 60.0
_WEEKEND_MIN_HOURS = 40.0
_WEEKEND_MAX_HOURS = 58.0

# Daily-pattern recognition (2026-07-11, found running --scan --force on the
# real cache for the first time: XAUUSD has a ~65min quiet window every
# weekday around 23:55-01:00 UTC at this broker - a routine daily
# settlement/quote break, not a hole, but it isn't a fixed constant we can
# hardcode the way the weekly Fri-close is (every broker/symbol's daily
# break time differs, some symbols have none at all). Detected from the
# data itself instead: a gap whose (time-of-day, duration) recurs this many
# times or more across the window is a routine daily break, not a hole.
_DAILY_PATTERN_MIN_OCCURRENCES = 3
_DAILY_PATTERN_TIME_BUCKET_MIN = 5.0
_DAILY_PATTERN_DURATION_BUCKET_MIN = 10.0

# Known-holiday recognition (2026-07-16, market_calendar.py - see that
# module's docstring): a once-a-year market holiday matches NEITHER of the
# two patterns above (not weekly, and doesn't repeat often enough within
# one window to trip the daily-pattern detector), so every holiday-
# spanning window used to need a fresh manual mark_verified() call. A gap
# starting within this many days of a known holiday is now dropped the
# same way the weekly/daily patterns are - not shown, not blocking.
_HOLIDAY_TOLERANCE_DAYS = 1


def _tag_known_holiday_gaps(gaps: list[dict]) -> list[dict]:
    """TAGS holiday-adjacent gaps ("holiday": name) instead of DROPPING them
    (the pre-2026-07-19 behavior). Real incident that forced the change:
    EURCHF's cache is missing the ENTIRE trading day 2025-01-21 (a genuine
    broker-side tick-history hole - a fresh forced redownload also returns
    zero ticks for the day, while the real Tester's own sync HAD it and
    traded straight through), and the silent drop hid it completely
    (quality reported gaps=[]) just because the hole starts within a day of
    MLK Day 2025-01-20. FX pairs trade US holidays - only metals/indices
    reliably observe them - so holiday proximity alone can never justify
    hiding a gap. The tag keeps the friction win the calendar was built for
    (scan_gap_reports skips holiday-tagged gaps by default, so XAUUSD's
    genuine MLK/Presidents-Day closures don't nag every scan) while the
    sidecar and fetch-time warnings stay honest; the interactive patch
    review's M1 cross-check gives the final verdict per gap."""
    for g in gaps:
        # DURATION CEILING (2026-08-09). A market closure lasts hours, not
        # months - yet the containment rule below tagged EURCHF's three
        # 1488h (two-month) holes "Independence Day"/"New Year's Day" and
        # EURGBP's three "Thanksgiving"/"Good Friday", because any span
        # that long necessarily CONTAINS some holiday. Repair then skipped
        # them as holiday closures and reported "+0 ticks, fully healed".
        # The bound is _MAX_HOLIDAY_HOURS - the same number the auto-review
        # uses to judge an excusable closure, so the two rules cannot
        # disagree about what a plausible holiday closure is.
        if g["duration_hours"] > _MAX_HOLIDAY_HOURS:
            continue
        holiday = market_calendar.nearest_holiday(pd.Timestamp(g["start"]), _HOLIDAY_TOLERANCE_DAYS)
        if holiday is None:
            # weekend+holiday combo spans START days before the holiday
            # itself (Fri 2022-12-23 close -> Mon Xmas -> Tue reopen, 58h+):
            # start-proximity alone missed every such 2022/2023 span, so
            # they kept nagging as 58-82h "non-holiday" holes (2026-07-27).
            # Tag by CONTAINMENT too: any known holiday INSIDE the span.
            day = pd.Timestamp(g["start"]).normalize()
            end_ts = pd.Timestamp(g["end"])
            while day <= end_ts and holiday is None:
                holiday = market_calendar.nearest_holiday(day, 0)
                day += pd.Timedelta(days=1)
        if holiday is not None:
            g["holiday"] = holiday
    return gaps


def _daily_pattern_key(gap: dict) -> tuple[float, float]:
    start = pd.Timestamp(gap["start"])
    minute_of_day = start.hour * 60 + start.minute
    time_bucket = round(minute_of_day / _DAILY_PATTERN_TIME_BUCKET_MIN) * _DAILY_PATTERN_TIME_BUCKET_MIN
    duration_bucket = (round(gap["duration_hours"] * 60 / _DAILY_PATTERN_DURATION_BUCKET_MIN)
                        * _DAILY_PATTERN_DURATION_BUCKET_MIN)
    return (time_bucket, duration_bucket)


# A ROUTINE daily break is minutes long. Without this ceiling the filter
# classified THREE IDENTICAL TWO-MONTH holes in EURCHF (Jul-Aug 2023,
# Jan-Feb 2024, Jul-Aug 2025 - each exactly 1488.18h, each starting at the
# same clock minute, 23:54, because the last tick before any absence is the
# last tick of a trading day) as "a daily broker break pattern" and
# swallowed all three (found 2026-08-09). Repetition alone is NOT
# routineness: systematic archive loss repeats too, and month-sized spans
# repeat at the same length by construction. The density registry - the
# redundant check - is what caught the windows; the primary detector was
# blind to the largest holes in the file while dutifully reporting 38h
# Christmas closures around them.
_DAILY_PATTERN_MAX_HOURS = 6.0


def _drop_routine_daily_gaps(gaps: list[dict]) -> list[dict]:
    if len(gaps) < _DAILY_PATTERN_MIN_OCCURRENCES:
        return gaps
    counts: dict[tuple, int] = {}
    for g in gaps:
        if g["duration_hours"] > _DAILY_PATTERN_MAX_HOURS:
            continue                    # too long to ever be "routine daily"
        k = _daily_pattern_key(g)
        counts[k] = counts.get(k, 0) + 1
    return [g for g in gaps
            if g["duration_hours"] > _DAILY_PATTERN_MAX_HOURS
            or counts.get(_daily_pattern_key(g), 0) < _DAILY_PATTERN_MIN_OCCURRENCES]


def _is_second_resolution(times, tail_only: bool = False) -> bool:
    """True when the timestamps are second-floored (the legacy pre-time_msc
    representation). tail_only judges just the last ~100k rows - the right
    question for APPEND boundaries on files that are already mixed (e.g. an
    s head + ms tail assembled before the 2026-07-26 ms switch)."""
    t = np.asarray(times).astype("datetime64[ns]").astype("int64")
    if not len(t):
        return False
    if tail_only:
        t = t[-100_000:]
    sample = t[:: max(len(t) // 100_000, 1)]
    return float(((sample % 1_000_000_000) != 0).mean()) < 0.5


def entry_resolution(path: str) -> str:
    """'ms' | 's' | 'mixed' verdict for a cached tick parquet, judged from
    its first and last row groups (cheap - no full read). 's' and 'mixed'
    are the legacy pre-time_msc representations being retired (2026-07-26);
    assert_data_verified refuses them unless consciously accepted."""
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(path)
    head = pf.read_row_group(0, columns=["time"]).column("time").to_numpy()[:50_000]
    tail = pf.read_row_group(pf.metadata.num_row_groups - 1,
                             columns=["time"]).column("time").to_numpy()[-50_000:]

    def _ms_frac(t):
        if not len(t):
            return 1.0
        return float(((t.astype("datetime64[ns]").astype("int64") % 1_000_000_000) != 0).mean())
    fh, ft = _ms_frac(head), _ms_frac(tail)
    if fh > 0.5 and ft > 0.5:
        return "ms"
    if fh < 0.5 and ft < 0.5:
        return "s"
    return "mixed"


def splice_into_gap(extra: pd.DataFrame, gap_start, gap_end, second_base: bool) -> pd.DataFrame:
    """Rows of `extra` STRICTLY inside the empty region between two existing
    flanking ticks (detect_gaps start/end semantics). On a second-floored
    base the whole boundary SECONDS are excluded and the kept rows are
    floored to seconds - never mix ms rows into an s file: the same real
    tick then exists twice (12:00:05.000 vs 12:00:05.166) and no exact-time
    dedupe can see it (the 2026-07-26 AUDCAD corruption class).

    NOTE the counterpart rule: exact-time drop_duplicates(subset="time")
    over a merged frame is BANNED on tick data - honest second-floored
    files keep 50-60% same-second rows (distinct real ticks), and a global
    dedupe silently collapses the whole file to <=1 tick/second (the
    thinning class the density registry was built to catch). Merges must
    splice disjoint regions instead - this helper is that splice."""
    lo, hi = pd.Timestamp(gap_start), pd.Timestamp(gap_end)
    if second_base:
        keep = extra[(extra["time"] >= lo.floor("s") + pd.Timedelta(seconds=1))
                     & (extra["time"] < hi.floor("s"))].copy()
        keep["time"] = keep["time"].dt.floor("s")
        return keep
    return extra[(extra["time"] > lo) & (extra["time"] < hi)]


def detect_gaps(times, threshold_minutes: float = _DEFAULT_GAP_THRESHOLD_MINUTES,
                 date_from: datetime | None = None, date_to: datetime | None = None) -> list[dict]:
    """Scans sorted tick timestamps for holes in the history: any stretch
    with no ticks longer than threshold_minutes, EXCLUDING (a) the routine
    weekly market closure (a gap starting on a Friday and lasting the usual
    ~42-52h) and (b) a routine DAILY broker break recognized from the data
    itself (see _drop_routine_daily_gaps). A gap starting within a day of a
    known market holiday is KEPT but TAGGED ("holiday": name, see
    _tag_known_holiday_gaps - it used to be silently dropped, which masked
    EURCHF's genuinely missing 2025-01-21 trading day behind MLK Day;
    scan_gap_reports still skips tagged gaps by default so routine metal/
    index holiday closures don't nag). Everything else this size or bigger
    is a genuine broker-side
    gap in the recorded history - worth surfacing, since a real MT5
    backtest over the same window sees the same hole and reports it as
    reduced History Quality %, while our cache used to stay silent about
    it.

    EDGE COVERAGE (2026-09-07, T-241 p.3). np.diff sees only the holes
    BETWEEN ticks, so a tape that is short at the HEAD or the TAIL of the
    requested window produces no delta at all and used to report a
    spotless `gaps: []`. Measured: a re-downloaded EURUSD tape for
    2025-01-01..2025-06-22 stopped at 2025-04-30T23:55 (the terminal's
    monthly .tkc boundary) - 10 825 483 ticks instead of 14 984 349, a
    quarter of the window missing, quality sidecar `bad_data_percent: 0.0`,
    and the determinism gate went red for a week with the engine blameless.
    Pass date_from/date_to (every caller in this module holds them) and the
    missing head/tail stretches become ordinary gap entries tagged
    "edge": "head" / "tail" / "all" (the last for a tape with no ticks at
    all). The stretch is measured in TRADING seconds (_trading_seconds_
    between), so a window whose date_to falls inside the weekly closure -
    date_to Sunday, last tick Friday 21:00 - is NOT a tail hole. Without
    the bounds the behaviour is exactly what it was."""
    t = np.asarray(times)
    gaps: list[dict] = []
    if len(t) >= 2:
        deltas = np.diff(t).astype("timedelta64[s]").astype(np.float64)
        idx = np.where(deltas > threshold_minutes * 60.0)[0]
        for i in idx:
            start = pd.Timestamp(t[i])
            end = pd.Timestamp(t[i + 1])
            hours = deltas[i] / 3600.0
            if start.weekday() == 4 and _WEEKEND_MIN_HOURS <= hours <= _WEEKEND_MAX_HOURS:
                continue  # ordinary weekly closure, not a hole
            gaps.append({"start": start.isoformat(), "end": end.isoformat(), "duration_hours": round(hours, 2)})
        gaps = _tag_known_holiday_gaps(_drop_routine_daily_gaps(gaps))
    head, tail = _edge_gaps(t, threshold_minutes, date_from, date_to)
    return head + gaps + tail


def _edge_gaps(t, threshold_minutes: float, date_from: datetime | None,
                date_to: datetime | None) -> tuple[list[dict], list[dict]]:
    """The head/tail halves of detect_gaps' edge coverage - see its
    docstring. Returns ([head], [tail]); either may be empty, and both are
    empty when no bounds were given. The edge entries carry the same
    start/end/duration_hours shape as an internal gap (so _warn_gaps,
    scan_gap_reports, _oversized_non_holiday_gaps and the patch flow read
    them without a special case) plus "edge" and "trading_hours" - the
    latter is what _quality_from_gaps charges to bad_data_percent, because
    a 51-day tail is 51 TRADING days short, not 51 calendar ones.

    Two deliberately conservative bars, both set by a read-only sweep of the
    370 windows in the working cache on 2026-09-07 (see the constants):
    the WIDE weekly closure and _EDGE_MIN_TRADING_HOURS. An edge cannot be
    recognized as routine the way an internal gap can - it happens once, so
    _drop_routine_daily_gaps has no pattern to find - which is why the bar
    it has to clear is set high enough to sit above every session-boundary
    artifact that sweep found."""
    if date_from is None or date_to is None:
        return [], []
    lo_bound, hi_bound = pd.Timestamp(date_from), pd.Timestamp(date_to)
    if hi_bound <= lo_bound:
        return [], []
    threshold_s = max(threshold_minutes * 60.0, _EDGE_MIN_TRADING_HOURS * 3600.0)

    def _entry(lo: pd.Timestamp, hi: pd.Timestamp, edge: str) -> list[dict]:
        missing = _trading_seconds_between(lo, hi, _EDGE_CLOSURE_HOURS)
        if missing <= threshold_s:
            return []
        g = {"start": lo.isoformat(), "end": hi.isoformat(),
             "duration_hours": round((hi - lo).total_seconds() / 3600.0, 2),
             "trading_hours": round(missing / 3600.0, 2), "edge": edge}
        # tagged, never dropped: a tail that stops on Christmas Eve reads
        # as a closure to a human, and scan_gap_reports' default filter
        # then spares it - the same contract internal gaps have. Length
        # ceilings inside the tagger keep a month-scale edge untagged.
        return _tag_known_holiday_gaps([g])

    if not len(t):
        # no ticks at all: the whole window is missing. The old code
        # returned [] here (len(t) < 2), i.e. an empty tape was reported as
        # perfect data.
        return _entry(lo_bound, hi_bound, "all"), []
    first, last = pd.Timestamp(t[0]), pd.Timestamp(t[-1])
    head = _entry(lo_bound, first, "head") if first > lo_bound else []
    tail = _entry(last, hi_bound, "tail") if last < hi_bound else []
    return head, tail


# The two bars an EDGE has to clear, both measured, not guessed (2026-09-07,
# T-241 p.3: a read-only sweep of all 370 windows in /d/Nevod_tick_cache,
# comparing each tape's first/last tick against the window bounds its own
# sidecar records).
#
# WIDE CLOSURE. _trading_seconds models the weekly closure as Fri 21:00 ->
# Sun 21:00. This broker's tapes actually open Monday 00:00 and close Friday
# ~23:55, so taking the 21:00 model literally invented a 3.0h "missing tail"
# on every window ending on a Monday and a 3.1h "missing head" on every one
# starting on a weekend - 60+ live windows, each of which the run gate would
# then have refused. The 3-hour disagreement is a CONVENTION, not absent
# data. So the edge test alone measures against the widest plausible
# closure, Fri 21:00 + 51h = Mon 00:00: a boundary convention must never
# manufacture a hole.
#
# MINIMUM. Below this an edge is a session-boundary artifact, not a short
# tape: XAUUSD opens the day at 01:00 (its daily settlement break), which
# reads as a 1.0h head on ~30 windows. 2.5h is _ROLLOVER_MAX_HOURS - the
# bound this file already uses for "a short technical break at the day
# boundary" - so the two rules cannot disagree about what a session edge is.
# Everything the sweep found above this bar was a genuinely short tape:
# 20h heads, a 22h tail, and the incident itself at 885 trading hours.
_EDGE_CLOSURE_HOURS = 51.0
_EDGE_MIN_TRADING_HOURS = 2.5


def _trading_seconds_between(date_from: datetime, date_to: datetime,
                              closure_hours: float = 48.0) -> float:
    """RAW trading seconds in [date_from, date_to): calendar seconds minus
    the weekly closure, which starts Friday 21:00 and lasts closure_hours
    (48 -> Sun 21:00, the long-standing bad_data_percent model; the edge
    test passes _EDGE_CLOSURE_HOURS instead - see there). May legitimately
    be 0.0 (an interval lying wholly inside a weekend) - that is the whole
    point for _edge_gaps, which must not call a Friday-evening tape end a
    tail hole. _trading_seconds floors it at 1.0 for use as a denominator."""
    total = (date_to - date_from).total_seconds()
    if total <= 0:
        return 0.0
    weekend = 0.0
    cursor = date_from - timedelta(days=date_from.weekday())
    while cursor < date_to:
        fri_close = cursor.replace(hour=21, minute=0, second=0, microsecond=0) + timedelta(days=4)
        sun_open = fri_close + timedelta(hours=closure_hours)
        lo, hi = max(fri_close, date_from), min(sun_open, date_to)
        if hi > lo:
            weekend += (hi - lo).total_seconds()
        cursor += timedelta(days=7)
    return max(total - weekend, 0.0)


def _trading_seconds(date_from: datetime, date_to: datetime) -> float:
    """Calendar seconds in [date_from, date_to) minus the weekly Fri-close/
    Sun-open closures - the denominator for bad_data_percent, so a window
    that simply spans a normal weekend isn't reported as mostly bad data."""
    return max(_trading_seconds_between(date_from, date_to), 1.0)


def _quality_from_gaps(symbol: str, gaps: list[dict], date_from: datetime, date_to: datetime) -> dict:
    lo_bound, hi_bound = pd.Timestamp(date_from), pd.Timestamp(date_to)
    hole_seconds = 0.0
    for g in gaps:
        lo = max(pd.Timestamp(g["start"]), lo_bound)
        hi = min(pd.Timestamp(g["end"]), hi_bound)
        if hi > lo:
            # An EDGE hole (detect_gaps' head/tail coverage) is charged in
            # TRADING seconds, matching the denominator below: a tape 51
            # days short of its window is missing 51 trading days, and its
            # weekends were never data to begin with. The same wide closure
            # the edge test itself uses, so the number charged is the number
            # that qualified. INTERNAL gaps keep the calendar measure they
            # have had since 2026-07-11 - every sidecar and report on disk
            # was written with it.
            hole_seconds += (_trading_seconds_between(lo, hi, _EDGE_CLOSURE_HOURS)
                             if g.get("edge") else (hi - lo).total_seconds())
    bad_data_percent = round(100.0 * hole_seconds / _trading_seconds(date_from, date_to), 3)
    # symbol/date_from/date_to embedded so scan_gap_reports() can describe
    # an affected window without reverse-engineering the hashed cache
    # filename - see scripts/patch_tick_gaps.py --scan.
    return {
        "symbol": symbol, "date_from": date_from.isoformat(), "date_to": date_to.isoformat(),
        "gaps": gaps, "bad_data_percent": bad_data_percent,
    }


def _quality_path(cache_path: str) -> str:
    return cache_path + ".quality.json"


def _write_quality(cache_path: str, quality: dict) -> None:
    qp = _quality_path(cache_path)
    tmp = f"{qp}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(quality, f, indent=2)
    # WinError-5 tolerance (2026-07-29, WF OOS legs racing to materialize
    # the same fresh window): on Windows os.replace fails with
    # PermissionError while a concurrent racer holds/publishes the same
    # destination. Retry briefly; if the destination exists afterwards the
    # OTHER racer won with an equivalent report (same window, same
    # detector) - losing the race is not an error.
    for _attempt in range(6):
        try:
            os.replace(tmp, qp)
            return
        except PermissionError:
            if _attempt == 5:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                if not os.path.exists(qp):
                    raise
                return
            time.sleep(0.2 * (_attempt + 1))


def _warn_gaps(symbol: str, gaps: list[dict]) -> None:
    for g in gaps:
        holiday = g.get("holiday")
        note = (f" (near {holiday} - a routine closure for markets that observe it, "
                f"or a REAL missing FX day - review via scripts/patch_tick_gaps.py)"
                if holiday else "")
        if g.get("edge"):
            # named, not just counted: a head/tail hole means the TAPE is
            # short of the requested window, and the cure is a re-fetch of
            # the window, not a synthetic gap patch (T-241 p.3)
            note = (f" [{g['edge'].upper()} of the requested window - the tape does not reach it,"
                    f" {g.get('trading_hours', 0.0):.1f} trading hours missing; re-fetch the"
                    f" window]{note}")
        print(f"[tick_cache] WARNING: {symbol} tick history hole {g['duration_hours']:.1f}h "
              f"between {g['start']} and {g['end']}{note}", flush=True)


def _attempt_topup(symbol: str, df: pd.DataFrame, gaps: list[dict],
                    date_from: datetime | None = None,
                    date_to: datetime | None = None) -> tuple[pd.DataFrame, list[dict]]:
    """One retry per detected gap, re-requesting just that narrow
    sub-window (padded a couple minutes each side) straight from MT5. Some
    holes are an artifact of OUR fetch (a transient IPC hiccup, a chunk
    boundary in fetch_ticks_range) and come back filled; a genuine
    broker-side hole in the terminal's own tick history comes back empty
    and is reported as a real gap, same as MT5's own History Quality %
    would show for that window. Only called from the fresh-fetch path,
    where the caller is already connected to MT5.

    date_from/date_to are only carried through to the re-detection at the
    end, so the head/tail coverage entries survive a successful splice."""
    if not gaps:
        return df, gaps
    from . import mt5_feed
    pad = timedelta(minutes=2)
    sec_base = _is_second_resolution(df["time"].values)
    frames = [df]
    for g in gaps:
        if g.get("edge"):
            # NOT retried here on purpose (T-241 p.3): this loop is built
            # for narrow holes, and an edge stretch can be the better part
            # of the window - re-requesting it is a whole re-fetch, the
            # caller's decision (top_up_window), not a silent retry that
            # can cost an hour of terminal time inside a "top-up".
            continue
        lo = pd.Timestamp(g["start"]).to_pydatetime() - pad
        hi = pd.Timestamp(g["end"]).to_pydatetime() + pad
        try:
            extra = mt5_feed.fetch_ticks_range(symbol, lo, hi)
        except Exception as exc:                              # noqa: BLE001
            # РЕВЬЮ 31.08: молча проглоченный отказ транспорта неотличим от
            # настоящей дыры брокера, а док-строка выше заявляет пустой
            # ответ как "real gap, same as MT5's History Quality %". То есть
            # отказ scp/терминала отмывался в утверждение о КАЧЕСТВЕ ДАННЫХ,
            # на которое опираются все последующие выводы. Строка в лог -
            # чтобы дыра, рождённая транспортом, была отличима при разборе.
            print("[tick_cache] fetch failed, gap kept as-is: %s %s..%s (%r)"
                  % (symbol, g["start"], g["end"], exc), file=sys.stderr)
            continue
        if extra is not None and len(extra):
            # strictly inside the empty region only - never a global
            # exact-time dedupe over the merged frame (see splice_into_gap)
            keep = splice_into_gap(extra, g["start"], g["end"], sec_base)
            if len(keep):
                frames.append(keep)
    if len(frames) == 1:
        return df, gaps
    merged = (pd.concat(frames, ignore_index=True)
              .sort_values("time", kind="stable")
              .reset_index(drop=True))
    return merged, detect_gaps(merged["time"].values, date_from=date_from, date_to=date_to)


def load_quality(symbol: str, date_from: datetime, date_to: datetime,
                  cache_dir: str = _DEFAULT_CACHE_DIR) -> dict | None:
    """Reads the tick-hole/coverage report saved alongside the cache entry
    for this exact (symbol, date_from, date_to) window (see load_or_fetch/
    load_or_fetch_mmap) - None if this window was never fetched, or was
    cached before this feature existed and hasn't been re-loaded since (the
    sidecar is computed lazily on next load, not backfilled for old entries
    up front). {"gaps": [...], "bad_data_percent": ...} - attach as a
    result card's "warnings" field. date_from/date_to must match whatever
    was actually passed to the fetch call (e.g. the grace-extended
    fetch_date_to a caller used, not the original judged window) - the
    SAME future-clamp load_or_fetch applies is applied here too, or a
    caller whose grace pushed date_to past now() would silently miss the
    sidecar (real quality file cached under the clamped date_to)."""
    date_to = _clamp_future(date_to)
    path = _cache_path(symbol, date_from, date_to, cache_dir)
    qp = _quality_path(path)
    if not os.path.exists(qp):
        return None
    with open(qp, encoding="utf-8") as f:
        return json.load(f)


def mark_verified(symbol: str, date_from: datetime, date_to: datetime,
                   cache_dir: str = _DEFAULT_CACHE_DIR, verified_by: str = "user",
                   allow_large: bool = False, allow_thin: bool = False,
                   allow_second: bool = False) -> None:
    """Stamps {"verified": true, "verified_at": ..., "verified_by": ...}
    onto this window's .quality.json - a human has looked at whatever gaps
    remain (genuine broker outages M1 can't fill either, e.g. holiday
    closures) and accepted them as-is, so scan_gap_reports() (`--scan`)
    stops re-listing this window as "needs review" every time. The gaps
    themselves are untouched - this only records that a human signed off,
    same spirit as PATCH_LOG.md but for "reviewed, nothing to fix" instead
    of "patched". Call only after actually reviewing (scripts/
    patch_tick_gaps.py's interactive flow does this at the end of a
    review), never blindly.

    Refuses (LargeHoleError) to stamp a window whose largest non-holiday
    hole exceeds _MAX_AUTOVERIFY_HOLE_HOURS unless allow_large=True - the
    2026-07-25 fail-loud rule (see that constant). allow_large=True is a
    conscious human decision to accept a fundamentally incomplete window; it
    additionally records accepted_incomplete=True so assert_data_verified
    lets the window through despite the oversized hole. An automated caller
    (year_verify_campaign etc.) must NEVER pass allow_large=True.

    FIXED (2026-07-15): used to compute `path` from the RAW date_to before
    clamping it - load_quality() (called right below) clamps internally,
    so a future date_to (e.g. a grace-extended window whose end is past
    now()) made this write the verified stamp to a cache path that no real
    parquet ever lived at, while the actual (clamped-path) .quality.json -
    the one assert_data_verified() actually reads - stayed untouched at
    verified=false forever. Silent: no exception, just a stray orphan
    .quality.json next to nothing, and every subsequent tester run kept
    raising UnverifiedDataError as if mark_verified() had never been
    called. Now clamps BEFORE computing `path`, exactly like every other
    write path in this module (load_or_fetch/top_up/import_csv_export
    etc. all clamp date_to first thing)."""
    date_to = _clamp_future(date_to)
    path = _cache_path(symbol, date_from, date_to, cache_dir)
    quality = load_quality(symbol, date_from, date_to, cache_dir)
    if quality is None:
        raise ValueError(f"no .quality.json for {symbol} {date_from}..{date_to} - nothing to verify yet")
    oversized = _oversized_non_holiday_gaps(quality.get("gaps") or [])
    if oversized and not allow_large:
        worst = max(oversized, key=lambda g: g["duration_hours"])
        raise LargeHoleError(
            f"{symbol} {date_from.date()}..{date_to.date()} has a {worst['duration_hours']:.0f}h "
            f"non-holiday hole ({worst['start']}..{worst['end']}), over the "
            f"{_MAX_AUTOVERIFY_HOLE_HOURS:.0f}h auto-verify ceiling - refusing to mark_verified. "
            f"Heal it (scripts/tick_doctor.py --repair {symbol}) or, if the broker genuinely "
            f"lacks this history, accept it consciously with mark_verified(allow_large=True)"
        )
    quality["verified"] = True
    quality["verified_at"] = datetime.now().isoformat(timespec="seconds")
    quality["verified_by"] = verified_by
    if allow_large and oversized:
        quality["accepted_incomplete"] = True
    if allow_thin:
        # conscious human sign-off on a density-registry THIN verdict (the
        # 2026-07-26 thinning class); assert_data_verified honors this flag
        # the same way accepted_incomplete covers oversized holes
        quality["accepted_thin"] = True
    if allow_second:
        # conscious human sign-off on legacy second-floored (non-ms) tick
        # data - the representation being retired 2026-07-26; see
        # assert_data_verified's ms-resolution gate
        quality["accepted_second"] = True
    _write_quality(path, quality)


def _auto_review_quality(symbol: str, date_from: datetime, date_to: datetime,
                          quality: dict, cache_dir: str) -> dict | None:
    """Auto-review for the two hole classes a human has already effectively
    signed off on (2026-07-28, born from the fold0 burn: a freshly
    materialized 2022-06..2023-12 EURUSD slice re-discovered the Christmas
    2022 closure - holiday-labeled by the detector itself, present and
    accepted in every verified full-window sibling - and 240 trials died on
    "nobody has reviewed" before anyone saw it):

      1. Every remaining gap carries the detector's own holiday label AND
         is no longer than a real closure could be (_MAX_HOLIDAY_HOURS) ->
         stamp. The size bound is CRITICAL (2026-07-29, USDCAD burn): the
         detector labels a gap by the nearest holiday to its START, so a
         62-DAY data hole beginning near US Thanksgiving got tagged
         "Thanksgiving" and auto-stamped - USDCAD ran a WF fold missing
         four whole months (2022-11/12, 2023-05/06). A genuine market
         closure never exceeds ~4 days (Christmas+weekend ~82h); anything
         longer is a data hole regardless of the label. The oversized
         NON-holiday check (48h) runs before this and excludes holidays so
         legit ~58-82h closures pass - this bound re-catches the oversized
         ones the holiday label would otherwise wave through.
      2. A VERIFIED sibling entry of the same symbol whose window covers
         this one already lists every one of this window's gaps (same
         start/end, or a containing span) -> the human review of that
         sibling covered these exact holes; inherit the stamp with a
         pointer.

    Returns the refreshed quality dict after stamping, or None when neither
    rule applies (caller raises exactly as before - genuinely NEW holes
    still fail loud). Never raises."""
    gaps = quality.get("gaps") or []
    if not gaps or float(quality.get("bad_data_percent") or 0) > 10.0:
        return None  # >10% bad data is never rubber-stamped, human eyes only
    reason = None
    # a holiday LABEL only excuses a gap up to a real closure's length -
    # the detector tags by nearest-holiday-to-start, so a multi-week data
    # hole starting near a holiday is still a hole (USDCAD burn 2026-07-29)
    def _excusable(g: dict) -> bool:
        """Дыра, за которую человек уже фактически расписался.

        Два узких класса:
          1. ПРАЗДНИК с меткой самого детектора и в пределах длины настоящего
             закрытия. Детектор знает больше, чем любой рукописный список -
             он размечает Страстную пятницу, День памяти и даже Juneteenth;
          2. ОКНО СУТОЧНОГО РОЛЛОВЕРА - короткий технический перерыв брокера
             на границе суток. Метки у него нет, и до 08.08.2026 ОДНА такая
             дыра на 1.1 ч обрушивала правило целиком: у окна золота
             2024-03-01..2024-06-22 пять дыр из шести были размечены
             (Good Friday, Memorial Day, Juneteenth), а шестая - нет, и
             авто-разбор отказывал. Каждый фолд приходилось подписывать
             руками, причём подпись стирала следующая перекачка окна.

        Класс ролловера УЗКИЙ по построению: до 2.5 ч и только в часы 21-01.
        Шире делать нельзя - в такую щель пролезет обычный пропуск истории.
        """
        h = float(g.get("duration_hours") or 0)
        if g.get("holiday") and h <= _MAX_HOLIDAY_HOURS:
            return True
        try:
            hour = datetime.fromisoformat(str(g.get("start"))[:19]).hour
        except Exception:                                    # noqa: BLE001
            return False
        return h <= _ROLLOVER_MAX_HOURS and hour in _ROLLOVER_HOURS

    holiday_ok = all(_excusable(g) for g in gaps)
    if holiday_ok:
        reason = ("auto: every gap is either holiday-labeled within a real "
                  "closure's length, or a short daily-rollover break")
    else:
        def _span(g):
            try:
                return (datetime.fromisoformat(g["start"]), datetime.fromisoformat(g["end"]))
            except (KeyError, ValueError, TypeError):
                return None
        want = [s for s in (_span(g) for g in gaps) if s is not None]
        if len(want) != len(gaps):
            return None  # unparseable gap record - do not guess
        for name in sorted(os.listdir(cache_dir)):
            if not (name.startswith(f"{symbol}_") and name.endswith(".quality.json")
                    and "_rates" not in name):
                continue
            try:
                with open(os.path.join(cache_dir, name), encoding="utf-8") as f:
                    q2 = json.load(f)
                if not q2.get("verified") or q2.get("symbol") != symbol:
                    continue
                f2 = datetime.fromisoformat(q2["date_from"])
                t2 = datetime.fromisoformat(q2["date_to"])
            except (OSError, ValueError, KeyError, json.JSONDecodeError):
                continue
            if not (f2 <= date_from and t2 >= date_to):
                continue
            have = [s for s in (_span(g) for g in (q2.get("gaps") or [])) if s is not None]
            if all(any(hs <= ws and he >= we for hs, he in have) for ws, we in want):
                reason = f"auto: inherited from verified {name}"
                break
    if reason is None:
        return None
    try:
        mark_verified(symbol, date_from, date_to, cache_dir=cache_dir, verified_by=reason)
    except Exception:  # noqa: BLE001 - LargeHoleError etc.: fall through to the loud raise
        return None
    return load_quality(symbol, date_from, date_to, cache_dir)


class UnverifiedDataError(RuntimeError):
    """Raised by assert_data_verified() when a window's tick history has
    unresolved integrity holes nobody has ever explicitly signed off on -
    see mark_verified(). A tester run must never silently proceed on data
    known to be incomplete; the caller is expected to either patch the gap
    (scripts/patch_tick_gaps.py) or, for a genuine unfixable broker
    outage, review and mark_verified() it first."""


def _covering_quality(symbol: str, date_from: datetime, date_to: datetime,
                      cache_dir: str) -> dict | None:
    """Отчёт о качестве ПОКРЫВАЮЩЕГО файла, суженный до запрошенного отрезка.

    Своего файла у окна фолда обычно нет - его нарезают из более широкого,
    и отчёт лежит рядом с ШИРОКИМ. Судить надо именно его, иначе проверка
    смотрит в пустоту (см. комментарий в assert_data_verified).

    Дыры фильтруются по пересечению с [date_from, date_to]: широкое окно
    несёт дыры за весь свой срок, и большинство из них к запрошенному
    отрезку отношения не имеет. Признак verified у широкого окна означает,
    что человек просмотрел ВСЕ его дыры - значит и те, что попали в наш
    отрезок, тоже.
    """
    d = broker_cache_dir(cache_dir)
    entry = _find_covering_window(symbol, date_from, _clamp_future(date_to), d)
    if not entry:
        return None
    try:
        with open(_quality_path(entry), encoding="utf-8") as f:
            q = json.load(f)
    except Exception:                                        # noqa: BLE001
        return None
    if not isinstance(q, dict):
        return None
    inside = []
    for g in (q.get("gaps") or []):
        try:
            gs = datetime.fromisoformat(str(g.get("start"))[:19])
            ge = datetime.fromisoformat(str(g.get("end"))[:19])
        except Exception:                                    # noqa: BLE001
            inside.append(g)          # непонятную дыру считаем задевающей
            continue
        if ge > date_from and gs < date_to:
            inside.append(g)
    out = dict(q)
    out["gaps"] = inside
    out["quality_from_covering_window"] = os.path.basename(entry)
    return out


def assert_data_verified(symbol: str, date_from: datetime, date_to: datetime,
                          cache_dir: str = _DEFAULT_CACHE_DIR) -> dict | None:
    """The "only verified data reaches the tester" gate (2026-07-13, user
    checklist item 6). Every real engine caller (loadtest/
    supervisor_worker.py, remote/remote_worker.py) calls this right after
    loading ticks/bars instead of a bare load_quality() - previously the
    quality report was only ever attached to the result as an informational
    "warnings" field, with nothing anywhere refusing to compute a trial
    against data already known to have unresolved holes.

    A successfully synthetic-patched hole is NOT "unresolved" -
    apply_gap_patch already removes it from quality["gaps"] once filled
    (see its own docstring), so a patched window passes here without
    needing a separate verified stamp; only a genuine, still-open hole
    that nobody has reviewed blocks the run. A window with no quality
    sidecar yet (load_or_fetch/load_or_fetch_mmap always writes one - see
    their bodies - so this is only reachable before the FIRST such call
    for this exact window) is treated as "nothing detected yet", not as a
    reason to block; the caller's own load_or_fetch_mmap/load_or_fetch_rates
    calls, which must run before this to have any ticks to test against in
    the first place, are what actually produce the sidecar.

    Returns the quality dict unchanged (still meant to be attached as a
    result card's "warnings" field) so this is a drop-in replacement for a
    bare load_quality() call, not an extra step callers must remember."""
    quality = load_quality(symbol, date_from, date_to, cache_dir)
    if quality is None:
        # СУДИТЬ НАДО ТОТ ФАЙЛ, ИЗ КОТОРОГО ДАННЫЕ ВОЗЬМУТ (Т34, 08.08.2026).
        #
        # load_quality ищет отчёт по ТОЧНОМУ окну запроса. Но фолд почти
        # всегда обслуживается ПОКРЫВАЮЩИМ файлом: своего файла у окна
        # 2024-06-01..2024-09-01 нет, данные нарезаются из более широкого.
        # Отчёта по точному окну не существует, load_quality возвращала
        # None - и гейт пропускал. Молча, на всей основной массе работы: из
        # 20048 августовских прогонов отчёт несут лишь 28%.
        #
        # То есть «только проверенные данные» было отключено ровно там, где
        # нужнее всего, и это крупнее, чем неверный выбор окна.
        #
        # Берём отчёт ПОКРЫВАЮЩЕГО файла и оставляем в нём только дыры,
        # попадающие в запрошенный отрезок: дыра в декабре 2022 к фолду
        # июня 2024 отношения не имеет, и блокировать ею прогон было бы
        # такой же неправдой, только в другую сторону.
        quality = _covering_quality(symbol, date_from, date_to, cache_dir)
    if quality is None:
        # ОТСУТСТВИЕ ОТЧЁТА - НЕ РАЗРЕШЕНИЕ (Т34, 08.08.2026, требование
        # пользователя: «работа тестера должна проходить ТОЛЬКО на
        # верифицированных данных, механизм не должен допускать данных на
        # веру»).
        #
        # Здесь стояло `return quality`, то есть окно без отчёта проходило
        # гейт. Обоснование было такое: load_or_fetch всегда пишет сайдкар
        # раньше, значит None недостижим. Это ДОПУЩЕНИЕ, а не проверка, и
        # оно держится ровно до первого случая, когда сайдкар удалили
        # (уборка кэша), окно материализовали другим путём, или загрузчик
        # поменяли. Тогда гейт открывается молча - и это худший вид отказа,
        # потому что выглядит как успех.
        #
        # Сегодня разворот ничего не стоит: из 153 тиковых окон кэша БЕЗ
        # отчёта - НОЛЬ. То есть недостижимость, на которую опиралось
        # старое поведение, реальна, а значит отказ здесь не мешает работе,
        # но закрывает путь навсегда.
        raise UnverifiedDataError(
            f"{symbol} {date_from}..{date_to}: отчёта о качестве нет вовсе - "
            f"данные НЕ проверены никем. Тестер на непроверенных данных не "
            f"работает: загрузите окно через load_or_fetch/load_or_fetch_mmap "
            f"(они пишут отчёт), либо разберите дыры через "
            f"scripts/tick_doctor.py --repair {symbol}"
        )
    # Fail-loud on a month-scale hole even when a verified stamp is present
    # (2026-07-25): a mark_verified() stamp records "a human accepted the
    # remaining holes", but an oversized non-holiday hole may only be
    # accepted CONSCIOUSLY (mark_verified(allow_large=True), which sets
    # accepted_incomplete). Otherwise a stale/erroneous stamp - exactly the
    # USDJPY year_verify_campaign case - silently feeds a 2-month blackout to
    # the tester. This bites BEFORE the ordinary unverified check so a
    # verified-but-oversized window can't slip past it.
    oversized = _oversized_non_holiday_gaps(quality.get("gaps") or [])
    if oversized and not quality.get("accepted_incomplete"):
        worst = max(oversized, key=lambda g: g["duration_hours"])
        raise UnverifiedDataError(
            f"{symbol} {date_from}..{date_to} has a {worst['duration_hours']:.0f}h non-holiday "
            f"tick-history hole ({worst['start']}..{worst['end']}) over the "
            f"{_MAX_AUTOVERIFY_HOLE_HOURS:.0f}h ceiling"
            f"{' (verified stamp present but that never accepts a hole this large)' if quality.get('verified') else ''}"
            f" - heal it with scripts/tick_doctor.py --repair {symbol}, or accept it consciously "
            f"via mark_verified(allow_large=True) if the broker genuinely lacks this history"
        )
    if quality.get("gaps") and not quality.get("verified"):
        # AUTO-REVIEW (2026-07-28, WORKER_AUTONOMY: the fold0 burn) - two
        # narrow rules that dispose of holes a human has ALREADY effectively
        # reviewed, so a freshly materialized sub-window doesn't fail 250
        # trials on the same Christmas closure every verified full window
        # carries. Anything genuinely new still fails loud below.
        refreshed = _auto_review_quality(symbol, date_from, date_to, quality, cache_dir)
        if refreshed is not None:
            quality = refreshed
    if quality.get("gaps") and not quality.get("verified"):
        raise UnverifiedDataError(
            f"{symbol} {date_from}..{date_to} has {len(quality['gaps'])} unresolved tick-history "
            f"hole(s) (bad_data_percent={quality['bad_data_percent']}) that nobody has reviewed - "
            f"patch it (scripts/patch_tick_gaps.py) or tick_cache.mark_verified() it as a genuine "
            f"unfixable broker outage before this window can feed a tester run"
        )
    # DENSITY GATE (2026-07-26, user directive after the thin-data discovery):
    # detect_gaps is structurally blind to §5.9 THINNING - ticks flow
    # continuously, just at 2-3x lower density - which let 48/88 YEAR_VERIFY
    # jobs burn compute on py numbers that could never match the tester
    # (EURUSD 0.42 / USDJPY 0.36 / XAUUSD 0.34 of broker truth, all stamped
    # "verified"). The registry below records the broker's true per-month
    # counts at every genuine fresh download; here - the chokepoint BOTH
    # workers (loadtest/supervisor_worker + remote/remote_worker) pass through
    # right after loading ticks - the window is refused when it is thin
    # against known truth. accepted_thin (mark_verified(allow_thin=True)) is
    # the conscious human override, same contract as accepted_incomplete.
    dv = density_verdict(symbol, date_from, date_to, cache_dir)
    if dv["status"] == "thin" and not quality.get("accepted_thin"):
        raise UnverifiedDataError(
            f"{symbol} {date_from}..{date_to} tick data is THIN vs the broker-truth density "
            f"registry: worst month {dv['worst_month']} holds {dv['worst_ratio']:.0%} of the "
            f"{dv['worst_truth']:,} ticks the broker actually has ({dv['months_thin']} of "
            f"{dv['months_checked']} known months under the {_DENSITY_THIN_RATIO:.0%} floor). "
            f"This is §5.9 thinning, invisible to gap detection - refetch the window fresh "
            f"(scripts/refetch_thin_windows.py pattern / tick_doctor), or accept consciously "
            f"via mark_verified(allow_thin=True)"
        )
    if dv["status"] == "thin":
        quality = dict(quality)
        quality.setdefault("warnings", []).append(
            f"density: thin vs registry (worst {dv['worst_ratio']:.0%} in {dv['worst_month']}) "
            f"- accepted_thin override active")
    # MS-RESOLUTION GATE (2026-07-26, user directive "строгая проверка на
    # ms-тики"): the cache standard is TRUE millisecond ticks (time_msc) -
    # legacy second-floored files lose intra-second ordering fidelity and,
    # historically, arrived partly THINNED by the old dedupe merges. Refuse
    # to feed a tester run from an s/mixed entry unless a human consciously
    # accepted it (mark_verified(allow_second=True)) or the transition
    # escape hatch NEVOD_ALLOW_S_TICKS=1 is set. Judged on the exact/
    # covering entry that load_or_fetch would actually serve.
    if not quality.get("accepted_second") and not os.environ.get("NEVOD_ALLOW_S_TICKS"):
        entry = _cache_path(symbol, date_from, _clamp_future(date_to), cache_dir)
        if not os.path.exists(entry):
            entry = _find_covering_window(symbol, date_from, _clamp_future(date_to), cache_dir)
        if entry and os.path.exists(entry):
            try:
                res = entry_resolution(entry)
            except Exception:  # noqa: BLE001 - a resolution probe must never kill a run by itself
                res = "ms"
            if res != "ms":
                raise UnverifiedDataError(
                    f"{symbol} {date_from}..{date_to} would be served from a LEGACY "
                    f"{res}-resolution tick entry ({os.path.basename(entry)}) - the cache "
                    f"standard is true ms ticks (time_msc). Re-download it "
                    f"(scripts/redownload_ms.py --only {symbol}), or accept consciously via "
                    f"mark_verified(allow_second=True) / NEVOD_ALLOW_S_TICKS=1"
                )
    return quality


# --------------------------------------------------------- density registry
# Broker-truth tick density, recorded automatically at every GENUINE fresh
# download (mt5_feed.fetch_ticks_range's atomic branch - the one chokepoint
# every real chunk passes through) and enforced in assert_data_verified above.
# Registry shape: {symbol: {"YYYY-MM": {"n": count, "at": iso, "source": str}}}.
# MAX-SEMANTICS: a later thin re-serve must never LOWER the recorded truth -
# the registry is a floor, so record() only ever raises a month's count.
# Only FULL calendar months inside the fetched window are recorded (an edge
# partial month is indistinguishable from a thin one).

_DENSITY_REGISTRY_NAME = "density_registry.json"
_DENSITY_THIN_RATIO = 0.85   # entry month < 85% of registry truth => thin


def _density_registry_path(cache_dir: str = _DEFAULT_CACHE_DIR) -> str:
    return os.path.join(cache_dir, _DENSITY_REGISTRY_NAME)


def load_density_registry(cache_dir: str = _DEFAULT_CACHE_DIR) -> dict:
    try:
        with open(_density_registry_path(cache_dir), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _full_months(date_from: datetime, date_to: datetime) -> list[str]:
    """'YYYY-MM' keys of every calendar month FULLY inside [date_from, date_to)."""
    out = []
    m = pd.Timestamp(date_from).normalize()
    if m.day != 1 or m != pd.Timestamp(date_from):
        m = (m + pd.offsets.MonthBegin(1)).normalize()
    while True:
        nxt = m + pd.offsets.MonthBegin(1)
        if nxt > pd.Timestamp(date_to):
            break
        out.append(f"{m.year:04d}-{m.month:02d}")
        m = nxt
    return out


def record_density(symbol: str, times, date_from: datetime, date_to: datetime,
                    cache_dir: str = _DEFAULT_CACHE_DIR, source: str = "fetch") -> int:
    """Fold a genuine fresh download's per-full-month tick counts into the
    registry (max-semantics). `times` is the datetime64 array/Series of the
    fetched ticks. Returns how many months were raised/added. NEVER raises -
    a registry hiccup must not break a download (it only weakens the gate
    until the next fetch)."""
    try:
        months = _full_months(date_from, date_to)
        if not months:
            return 0
        counts = _month_counts_fast(times)
        reg = load_density_registry(cache_dir)
        sym = reg.setdefault(symbol, {})
        changed = 0
        now = datetime.now().isoformat(timespec="seconds")
        for mk in months:
            n = int(counts.get(mk, 0))
            if n <= 0:
                continue      # an empty full month in a FRESH download = market
                              # closure/no listing; not evidence of truth
            prev = int((sym.get(mk) or {}).get("n") or 0)
            if n > prev:
                sym[mk] = {"n": n, "at": now, "source": source}
                changed += 1
        if changed:
            os.makedirs(cache_dir, exist_ok=True)
            # PID-scoped tmp: a shared ".tmp" name means two concurrent
            # fetches write the SAME scratch file and each publishes a
            # half-merged registry (found 2026-08-06 while fixing the
            # parquet-slice race; every other atomic write in this module
            # already scopes its tmp by pid).
            tmp = f"{_density_registry_path(cache_dir)}.{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(reg, f, indent=1, sort_keys=True)
            _replace_or_accept_winner(tmp, _density_registry_path(cache_dir))
        return changed
    except Exception as e:  # noqa: BLE001 - registry must never break a fetch
        print(f"[tick_cache] density registry update failed for {symbol}: {e!r}", flush=True)
        return 0


def density_continuity_suspects(times, date_from: datetime, date_to: datetime,
                                 floor: float = 0.5, span: int = 3) -> list[dict]:
    """Self-contained sanity for a FRESH download of months the registry has
    NO truth for yet (first-time history backfill, 2026-07-26 user question
    "как быть уверенным что снова не натяну лажу?"): against WHAT would you
    judge a never-seen month? Against its own neighbors - real §5.9 thinning
    is 2-3x and month-scale, while genuine seasonal variation (even a
    holiday-heavy December) stays well above half its neighborhood.

    Returns [{month, n, neighbor_median, ratio}] for every FULL month whose
    tick count is under `floor` x median of its non-zero neighbor months
    within +-span. Empty list = continuity looks sane. Needs >=3 neighbor
    samples to judge at all (a 2-month backfill has no basis for a verdict).

    NB: record_density will happily record even a thin garbage fetch as the
    registry floor (max-semantics repairs that on the next denser fetch) -
    THIS check is the tripwire for exactly that first-fetch case."""
    try:
        months = _full_months(date_from, date_to)
        if len(months) < 4:
            return []
        counts = _month_counts_fast(times)
        vals = {mk: int(counts.get(mk, 0)) for mk in months}
        out = []
        for i, mk in enumerate(months):
            neigh = [vals[m] for j, m in enumerate(months)
                     if j != i and abs(j - i) <= span and vals[m] > 0]
            if len(neigh) < 3 or vals[mk] <= 0:
                continue
            med = float(np.median(neigh))
            if med > 0 and vals[mk] < floor * med:
                out.append({"month": mk, "n": vals[mk],
                            "neighbor_median": int(med),
                            "ratio": round(vals[mk] / med, 3)})
        return out
    except Exception as e:  # noqa: BLE001 - a sanity check must never break a fetch
        print(f"[tick_cache] density_continuity_suspects failed: {e!r}", flush=True)
        return []


def _entry_month_counts(symbol: str, date_from: datetime, date_to: datetime,
                         cache_dir: str) -> "pd.Series | None":
    """Per-month tick counts of the cached exact-window entry. Prefers the
    .times.npy mmap sidecar (milliseconds even on 100M rows); falls back to
    the parquet's time column; None when the entry does not exist."""
    path = _cache_path(symbol, date_from, _clamp_future(date_to), cache_dir)
    times = None
    sidecar = path + ".times.npy"
    if os.path.exists(sidecar):
        try:
            times = np.load(sidecar, mmap_mode="r")
        except Exception:  # noqa: BLE001
            times = None
    if times is None:
        if not (os.path.exists(path) and _parquet_ok(path)):
            return None
        times = pd.read_parquet(path, columns=["time"])["time"].values
    return _month_counts_fast(times)


_MONTH_COUNT_CHUNK = 8_000_000   # ~64MB of datetime64 per chunk, bounded


def _month_counts_fast(times) -> dict:
    """{'YYYY-MM': count} via vectorized numpy month bucketing - the pandas
    to_period path took ~160s on a 150M-row multi-year entry (measured live
    2026-07-26), np.unique on datetime64[M] does the same in seconds.

    CHUNKED (2026-07-30): .astype() on a mmap sidecar forces a full private
    copy - a 302M-tick gold entry allocated a 2.4GB array and OOM-crashed the
    gui-server's tickman panel. Iterate in bounded slices so the mmap is never
    materialized whole; per-chunk unique counts accumulate into the dict."""
    n = len(times)
    acc: dict = {}
    for i in range(0, n, _MONTH_COUNT_CHUNK):
        chunk = np.asarray(times[i:i + _MONTH_COUNT_CHUNK]).astype(
            "datetime64[ns]").astype("datetime64[M]")
        uniq, cnt = np.unique(chunk, return_counts=True)
        for u, c in zip(uniq, cnt):
            acc[str(u)] = acc.get(str(u), 0) + int(c)
    return acc


def density_verdict(symbol: str, date_from: datetime, date_to: datetime,
                     cache_dir: str = _DEFAULT_CACHE_DIR,
                     n_ticks: int | None = None) -> dict:
    """Compare a window against the registry's broker truth.

    Two modes:
    - default: per-FULL-month counts of the cached entry vs registry months
      (only months present in BOTH are judged - no truth, no verdict);
    - n_ticks: approximate total mode for POST-HOC checks of an already-
      recorded run (e.g. a worker payload's tick_count) - expected total is
      the day-coverage-prorated sum of registry months overlapping the
      window.

    status: 'ok' | 'thin' | 'unknown' (no registry truth / no entry).
    NEVER raises - the CALLER decides whether thin is fatal."""
    out = {"status": "unknown", "months_checked": 0, "months_thin": 0,
           "worst_ratio": None, "worst_month": None, "worst_truth": None}
    try:
        reg = load_density_registry(cache_dir).get(symbol) or {}
        if not reg:
            return out
        if n_ticks is not None:
            lo, hi = pd.Timestamp(date_from), pd.Timestamp(_clamp_future(date_to))
            expected = 0.0
            months_used = 0
            for mk, rec in reg.items():
                m0 = pd.Timestamp(mk + "-01")
                m1 = m0 + pd.offsets.MonthBegin(1)
                ov = (min(hi, m1) - max(lo, m0)).total_seconds()
                if ov <= 0:
                    continue
                expected += rec["n"] * ov / (m1 - m0).total_seconds()
                months_used += 1
            if not months_used or expected <= 0:
                return out
            ratio = n_ticks / expected
            out.update(months_checked=months_used, worst_ratio=round(ratio, 3),
                       worst_month="(total)", worst_truth=int(expected),
                       months_thin=int(ratio < _DENSITY_THIN_RATIO),
                       status="thin" if ratio < _DENSITY_THIN_RATIO else "ok")
            return out
        counts = _entry_month_counts(symbol, date_from, date_to, cache_dir)
        if counts is None:
            return out
        worst = None
        checked = thin = 0
        for mk in _full_months(date_from, _clamp_future(date_to)):
            rec = reg.get(mk)
            if not rec or not rec.get("n"):
                continue
            checked += 1
            ratio = float(counts.get(mk, 0)) / rec["n"]
            if worst is None or ratio < worst[0]:
                worst = (ratio, mk, rec["n"])
            if ratio < _DENSITY_THIN_RATIO:
                thin += 1
        if not checked:
            return out
        out.update(months_checked=checked, months_thin=thin,
                   worst_ratio=round(worst[0], 3), worst_month=worst[1],
                   worst_truth=worst[2], status="thin" if thin else "ok")
        return out
    except Exception as e:  # noqa: BLE001 - a broken verdict must not kill a caller
        print(f"[tick_cache] density_verdict failed for {symbol}: {e!r}", flush=True)
        return out


_CACHE_FILENAME_RE = re.compile(r"^(.+)_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_[0-9a-f]{16}\.parquet$")


def _find_prior_window(symbol: str, date_from: datetime, date_to: datetime,
                        cache_dir: str) -> tuple[str, datetime] | None:
    """Newest existing cache entry for this exact (symbol, date_from) whose
    date_to is still short of the requested date_to - the window top_up()
    should extend rather than re-fetch from scratch. None if no such entry
    exists (e.g. never fetched, or only fetched with a different
    date_from). Filenames are parsed to midnight - see _cache_path/
    ensure_all_quality_computed, matches every real caller in this repo."""
    if not os.path.isdir(cache_dir):
        return None
    best = None
    for name in os.listdir(cache_dir):
        m = _CACHE_FILENAME_RE.match(name)
        if not m or m.group(1) != symbol:
            continue
        old_from = datetime.strptime(m.group(2), "%Y-%m-%d")
        old_to = datetime.strptime(m.group(3), "%Y-%m-%d")
        if old_from != date_from or old_to >= date_to:
            continue
        if best is None or old_to > best[1]:
            best = (os.path.join(cache_dir, name), old_to)
    return best


def _parquet_ok(path: str) -> bool:
    """Cheap magic-byte integrity check: a valid parquet begins AND ends with
    b'PAR1'. An interrupted write leaves an all-zero/truncated stub (seen
    2026-07-25: 6 EURUSD *_rates.parquet, 32KB of zeros) that raises ArrowInvalid
    only at READ time. Checking it here lets the covering-window scan SKIP the
    corrupt file (and callers re-fetch) instead of hard-crashing on it."""
    try:
        if os.path.getsize(path) < 8:
            return False
        with open(path, "rb") as fh:
            if fh.read(4) != b"PAR1":
                return False
            fh.seek(-4, 2)
            return fh.read(4) == b"PAR1"
    except OSError:
        return False


_SAID: set = set()


def _log_once(msg: str) -> None:
    """Сказать один раз за процесс. Выбор окна происходит на каждом
    обращении к кэшу; предупреждение без этого залило бы лог и перестало
    читаться - а перестающее читаться предупреждение равно молчанию."""
    if msg in _SAID:
        return
    _SAID.add(msg)
    print(msg, flush=True)


def _window_is_trustworthy(cache_path: str) -> bool:
    """Можно ли этому окну доверять БЕЗ веры на слово.

    Два случая, и только они:
      * человек подписал окно (verified) - значит дыры в нём просмотрены и
        приняты как настоящие простои брокера;
      * дыр нет вовсе - подписывать нечего.

    Отсутствие отчёта о качестве - НЕ доверие. Старые записи кэша сайдкар
    получают лениво, и «файла нет» означает «никто не смотрел», а не «всё
    хорошо». Такое окно годится только как запасной вариант, и решать по
    нему обязан гейт, а не этот выбор.
    """
    try:
        qp = _quality_path(cache_path)
        if not os.path.exists(qp):
            return False
        with open(qp, encoding="utf-8") as f:
            q = json.load(f)
    except Exception:                                        # noqa: BLE001
        return False
    if not isinstance(q, dict):
        return False
    if q.get("verified"):
        return True
    gaps = q.get("gaps")
    return isinstance(gaps, list) and not gaps


def _find_covering_window(symbol: str, date_from: datetime, date_to: datetime,
                           cache_dir: str, prefer_widest: bool = False) -> str | None:
    """Path to the SMALLEST already-cached tick window for this symbol that
    fully CONTAINS [date_from, date_to], regardless of its own exact
    date_from/date_to (unlike _find_prior_window, which only extends a
    window sharing the SAME date_from). STATE.md KNOWN ISSUE (2026-07-14):
    load_or_fetch's require_cache=True path used to raise CacheMiss on any
    exact-filename miss even when a wider window trivially covered the
    same range - 9 fresh reference-catalog campaigns failed their FARMNODE
    half this way in one night, worked around by hand with a since-deleted
    scratch script (materialize_exact_window.py). This is that fix, made
    permanent. "Smallest covering" (not "first found") keeps the slice
    below as cheap as possible when several wider windows would qualify.

    ПРИГОДНОСТЬ ИДЁТ ПЕРЕД РАЗМЕРОМ (Т34, 08.08.2026). Раньше выбиралось
    наименьшее покрывающее окно БЕЗ ОГЛЯДКИ на то, проверено ли оно, и это
    ровно «данные на веру»: у золота нашлось узкое окно 2023-12-01..2024-03-22
    с пятью непроверенными дырами (9.16% плохих), при том что широкое
    2022-06-01..2026-07-28 подписано и покрывает ВСЕ фолды. Все три чемпиона
    легли на UnverifiedDataError - гейт сработал, но прогон встал там, где
    годные данные лежали рядом.

    ПРИГОДНЫМ считается окно, которое человек подписал (verified) ИЛИ у
    которого дыр нет вовсе - во втором случае подписывать нечего, и требовать
    подпись значило бы блокировать заведомо чистые данные (так работали 20 из
    50 фолдов FX-корзины, проверено 08.08).

    Порядок выбора: сначала пригодные, среди них наименьшее; если пригодных
    нет - наименьшее из остальных, и пусть решает гейт. Возвращать ничего в
    этом случае НЕЛЬЗЯ: тогда вызывающий полезет качать заново и получит те
    же дыры, а отказ станет молчаливым вместо громкого.

    prefer_widest МЕНЯЕТ ТОЛЬКО ВТОРОЙ КЛЮЧ, НЕ ПЕРВЫЙ (13.09.2026, T-281).
    Пригодность по-прежнему идёт раньше размера - правило Т34 оплачено золотом с
    9.16% дыр и не трогается. Меняется довод о размере: "наименьшее, чтобы срез был
    подешевле" верно для БУЛЕВОЙ МАСКИ, которая копирует пропорционально окну, и
    неверно для СРЕЗА memmap - там копии нет вовсе, а стоимость поиска границ
    логарифмическая, то есть от ширины окна не зависит. Зато ширина решает другое:
    все воркеры символа должны сесть на ОДИН файл, иначе общей копии на машину не
    выходит. Побочно это же лечит вечную свежесть узких срезов: пока вид цеплялся к
    наименьшему покрывающему, каждый такой срез читался и уборщик берёг его как
    "тронутый недавно" - 53 ГБ, которые не мог забрать никто.
    """
    if not os.path.isdir(cache_dir):
        return None
    best, best_span = None, None                 # пригодные
    fallback, fb_span = None, None               # всё остальное
    for name in os.listdir(cache_dir):
        m = _CACHE_FILENAME_RE.match(name)
        if not m or m.group(1) != symbol:
            continue
        old_from = datetime.strptime(m.group(2), "%Y-%m-%d")
        old_to = datetime.strptime(m.group(3), "%Y-%m-%d")
        if old_from > date_from or old_to < date_to:
            continue
        cand = os.path.join(cache_dir, name)
        if not _parquet_ok(cand):
            continue  # skip a corrupt/truncated cache file - re-fetched instead
        span = old_to - old_from
        if _window_is_trustworthy(cand):
            if best is None or ((span > best_span) if prefer_widest
                                else (span < best_span)):
                best, best_span = cand, span
        elif fallback is None or ((span > fb_span) if prefer_widest
                                  else (span < fb_span)):
            fallback, fb_span = cand, span
    if best is not None:
        return best
    if fallback is not None:
        _log_once(f"tick_cache: для {symbol} {date_from:%Y-%m-%d}.."
                  f"{date_to:%Y-%m-%d} НЕТ проверенного покрывающего окна - "
                  f"беру {os.path.basename(fallback)}; если в нём есть "
                  f"неразобранные дыры, прогон обязан упасть на гейте")
    return fallback


def cache_edge(symbol: str, date_from: datetime,
               cache_dir: str = _DEFAULT_CACHE_DIR) -> datetime | None:
    """Newest cached tick-window END (date-level, midnight) among windows
    whose start covers date_from - the honest ceiling for a grace-extended
    fetch when the cache is the only source (2026-07-28 midnight-rollover
    fix, WORKER_AUTONOMY §5: at 00:00 _clamp_future starts chasing the NEW
    day while the cache still ends at yesterday's key, and every
    require_cache lookup - ticks AND rates - misses; the grace tail is
    best-effort by definition, so capping it at the cache edge is the
    correct semantics, not a data loss). None when nothing covers."""
    d = broker_cache_dir(cache_dir)
    if not os.path.isdir(d):
        return None
    best = None
    for name in os.listdir(d):
        m = _CACHE_FILENAME_RE.match(name)
        if not m or m.group(1) != symbol:
            continue
        f = datetime.strptime(m.group(2), "%Y-%m-%d")
        t = datetime.strptime(m.group(3), "%Y-%m-%d")
        if f <= date_from and (best is None or t > best):
            best = t
    return best


_RATE_CACHE_SUFFIX_RE = re.compile(r"_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_[0-9a-f]{16}_rates\.parquet$")


def _find_covering_rate_window(symbol: str, timeframe: str, date_from: datetime,
                                date_to: datetime, cache_dir: str) -> str | None:
    """Same idea as _find_covering_window, for the rates cache
    (_rate_cache_path's own "..._rates.parquet" naming) - matched by
    filename PREFIX on symbol_timeframe_ rather than a fully generic regex,
    which sidesteps ever having to split a symbol/timeframe pair back out
    of a string that could theoretically contain its own underscores."""
    if not os.path.isdir(cache_dir):
        return None
    prefix = f"{symbol}_{timeframe}_"
    best, best_span = None, None
    for name in os.listdir(cache_dir):
        if not name.startswith(prefix):
            continue
        m = _RATE_CACHE_SUFFIX_RE.search(name)
        if not m:
            continue
        old_from = datetime.strptime(m.group(1), "%Y-%m-%d")
        old_to = datetime.strptime(m.group(2), "%Y-%m-%d")
        if old_from > date_from or old_to < date_to:
            continue
        cand = os.path.join(cache_dir, name)
        if not _parquet_ok(cand):
            continue  # skip a corrupt/truncated rates cache file - re-fetched instead
        span = old_to - old_from
        if best is None or span < best_span:
            best, best_span = cand, span
    return best


def _epoch_utc(dt: datetime) -> int:
    """Matches how the MetaTrader5 python module itself converts a naive
    datetime for copy_rates_range/copy_ticks_range (UTC, via
    calendar.timegm(dt.utctimetuple()) - NOT dt.timestamp(), which reads
    the LOCAL timezone and would silently misalign against the raw epoch
    seconds fetch_rates_range leaves in its own "time" column - see that
    function's docstring)."""
    return calendar.timegm(dt.utctimetuple())


def _remove_cache_entry(path: str) -> None:
    for p in [path, _quality_path(path)] + [path + suffix for suffix, _ in _SIDECARS]:
        try:
            os.remove(p)
        except OSError:
            pass


def top_up(symbol: str, date_from: datetime, date_to: datetime, cache_dir: str = _DEFAULT_CACHE_DIR,
           pad_minutes: float = 5.0, prune_prior: bool = False, progress_cb=None) -> pd.DataFrame:
    """Keeping the cache current (2026-07-11, user request - "a week
    passes, I need to top up, how does that work") without re-fetching a
    multi-year window from scratch every time: finds the newest existing
    entry for this exact (symbol, date_from) that's shorter than the
    requested date_to, fetches ONLY the new tail [that entry's date_to,
    date_to] from MT5, merges it in, and re-runs the SAME gap detection +
    one-retry top-up + quality sidecar as a fresh fetch, over the FULL
    merged range - a hole straddling the old/new join is caught exactly
    like any other, not just holes inside the new tail.

    Always safe to call in place of load_or_fetch when a shorter window
    might already be cached: falls back to a plain load_or_fetch when (a)
    date_to is already covered, or (b) there's no prior window with this
    exact date_from to extend. prune_prior=True deletes the superseded
    entry's parquet/npy/quality files once the extended one is written
    (off by default - cache disk space is cheap, an old window some other
    card might still reference by its exact date_to is not).

    Caller must already be connected to MT5 (mt5_feed.connect()), same
    contract as load_or_fetch's fresh-fetch path. Doesn't write .npy mmap
    sidecars - same division of labor as load_or_fetch (load_or_fetch_mmap
    builds those lazily on the next load)."""
    os.makedirs(cache_dir, exist_ok=True)

    if is_cached(symbol, date_from, date_to, cache_dir):
        return load_or_fetch(symbol, date_from, date_to, cache_dir)

    prior = _find_prior_window(symbol, date_from, date_to, cache_dir)
    if prior is None:
        return load_or_fetch(symbol, date_from, date_to, cache_dir)

    old_path, old_date_to = prior
    old_df = pd.read_parquet(old_path)

    from . import mt5_feed
    delta_start = old_date_to - timedelta(minutes=pad_minutes)
    delta = mt5_feed.fetch_ticks_range(symbol, delta_start, date_to, progress_cb=progress_cb)

    # Append-splice, NOT exact-time dedupe (banned on tick merges - see
    # splice_into_gap's note): keep only delta rows strictly past the old
    # file's last tick; on a second-floored tail skip the whole partial
    # boundary second and floor the appended rows so the file's own
    # representation is preserved until its scheduled ms re-download.
    last = pd.Timestamp(old_df["time"].max())
    if _is_second_resolution(old_df["time"].values, tail_only=True):
        delta = delta[delta["time"] >= last.floor("s") + pd.Timedelta(seconds=1)].copy()
        delta["time"] = delta["time"].dt.floor("s")
    else:
        delta = delta[delta["time"] > last]
    merged = (pd.concat([old_df, delta], ignore_index=True)
              .sort_values("time", kind="stable")
              .reset_index(drop=True))

    gaps = detect_gaps(merged["time"].values, date_from=date_from, date_to=date_to)
    if gaps:
        merged, gaps = _attempt_topup(symbol, merged, gaps, date_from, date_to)

    new_path = _cache_path(symbol, date_from, date_to, cache_dir)
    merged.to_parquet(new_path, index=False)
    quality = _quality_from_gaps(symbol, gaps, date_from, date_to)
    _write_quality(new_path, quality)
    _warn_gaps(symbol, quality["gaps"])

    if prune_prior:
        _remove_cache_entry(old_path)

    return merged


def repair_window_holes(symbol: str, date_from: datetime, date_to: datetime,
                         cache_dir: str = _DEFAULT_CACHE_DIR, pad_hours: float = 2.0,
                         only_oversized: bool = False, progress_cb=None) -> dict:
    """Heals INTERIOR tick-history holes in an already-cached window by
    force-refetching each hole's span from the broker and splicing it in
    (2026-07-25, USDJPY 2-month-hole incident, core #108 UPDATE 46 - the
    automatic half of scripts/tick_doctor.py).

    Why this is distinct from top_up(): top_up only extends the TAIL past the
    cached date_to; it never re-requests a hole INSIDE an already-cached
    range, because that range "looks covered". A hole that opened because the
    broker terminal lacked that history the day we fetched (and has since
    healed) therefore sits forever until something re-requests exactly that
    span. This does. mt5_feed.fetch_ticks_range() force-deletes the stale
    per-month .tkc files first (see its docstring), so each refetch is a
    GENUINE fresh broker download - which fills BOTH our parquet cache AND
    the terminal's own tick base for that month, i.e. a subsequent real MT5
    tester pass sees the healed history too. A hole the broker genuinely
    still lacks comes back empty and is reported still-open (no synthetic
    fabrication - that stays the deliberate, capped, human apply_gap_patch
    flow).

    The rewrite goes through _write_entry_atomic, which recomputes quality
    from scratch and does NOT carry over any prior verified stamp - so a
    window that had been (wrongly) mark_verified over a real hole is
    re-judged honestly: healed -> no gaps -> passes assert_data_verified;
    still holed -> unverified -> blocks it. Caller must already be MT5-
    connected (mt5_feed.connect()). only_oversized=True repairs just the
    month-scale holes (> _MAX_AUTOVERIFY_HOLE_HOURS), the dangerous class,
    leaving small routine gaps for the ordinary review flow.

    Returns a report dict: before/after gap lists, which holes healed vs
    stayed open, and tick counts."""
    from . import mt5_feed
    date_to = _clamp_future(date_to)
    path = _cache_path(symbol, date_from, date_to, cache_dir)
    if not os.path.exists(path):
        # Exact-key miss is EXPECTED for windows fetched with date_to=now():
        # _cache_path hashes full isoformat datetimes, so a stored key like
        # "..2026-07-27T03:13:29.568466" can never be reconstructed from a
        # date-level request (2026-07-27: the AUDUSD 1464h-hole repair failed
        # exactly this way while the hole was live). Fall back to the smallest
        # covering cached window, same as load_or_fetch's require_cache path.
        covering = _find_covering_window(symbol, date_from, date_to,
                                         broker_cache_dir(cache_dir))
        if covering is None:
            raise CacheMiss(f"no cached window {symbol} {date_from.date()}..{date_to.date()} to repair")
        path = covering
        # Re-anchor the nominal window on the file actually being repaired so
        # the rewritten quality sidecar describes ITS bounds, not the request's.
        # Prefer the sidecar's exact datetimes; filename midnight otherwise
        # (ensure_all_quality_computed's convention).
        m = _CACHE_FILENAME_RE.match(os.path.basename(path))
        try:
            with open(_quality_path(path), encoding="utf-8") as f:
                q = json.load(f)
            date_from = datetime.fromisoformat(q["date_from"])
            date_to = datetime.fromisoformat(q["date_to"])
        except (OSError, ValueError, KeyError, TypeError):
            date_from = datetime.strptime(m.group(2), "%Y-%m-%d")
            date_to = datetime.strptime(m.group(3), "%Y-%m-%d")

    df = pd.read_parquet(path)
    # NO date_from/date_to here on purpose (T-241 p.3): this list drives MT5
    # REFETCHES, and an edge stretch can be a quarter of the window - chasing
    # it would turn a hole repair into a silent full re-download. The sidecar
    # this run rewrites is still honest about the edges: _write_entry_atomic
    # recomputes quality WITH the bounds.
    before = detect_gaps(df["time"].values)
    # skip both stored-tagged holidays AND live-detected holiday closures
    # (Fri-before-holiday starts the +-1-day tag misses) - they have no ticks
    # to fetch, so attempting them just burns poll rounds forever (2026-07-25).
    targets = [g for g in before
               if not g.get("holiday")
               and not is_holiday_closure(g["start"], g.get("duration_hours", 0))]
    if only_oversized:
        targets = _oversized_non_holiday_gaps(targets)

    pad = timedelta(hours=pad_hours)
    sec_base = _is_second_resolution(df["time"].values)
    frames = [df]
    attempted = []
    for gi, g in enumerate(targets, 1):
        lo = pd.Timestamp(g["start"]).to_pydatetime() - pad
        hi = pd.Timestamp(g["end"]).to_pydatetime() + pad
        attempted.append(g)
        if progress_cb is not None:
            progress_cb(f"добивка дыр: {gi}/{len(targets)} "
                        f"({g['start'][:10]}..{g['end'][:10]}, {g.get('duration_hours', 0):.0f}ч)")
        try:
            extra = mt5_feed.fetch_ticks_range(symbol, lo, hi, progress_cb=progress_cb)
        except Exception as e:  # noqa: BLE001
            print(f"[tick_doctor] refetch of {symbol} {g['start'][:16]}..{g['end'][:16]} "
                  f"failed: {e!r}", flush=True)
            continue
        if extra is not None and len(extra):
            # strictly inside the empty region - see splice_into_gap's note
            # on why global exact-time dedupe is banned on tick merges
            keep = splice_into_gap(extra, g["start"], g["end"], sec_base)
            if len(keep):
                frames.append(keep)

    report = {"symbol": symbol, "date_from": date_from.isoformat(), "date_to": date_to.isoformat(),
              "before": before, "attempted": attempted, "ticks_before": len(df)}

    if len(frames) == 1:  # nothing new fetched - broker still lacks all of it
        report.update({"after": before, "healed": [], "still_open": targets,
                        "ticks_after": len(df), "rewritten": False})
        return report

    merged = (pd.concat(frames, ignore_index=True)
              .sort_values("time", kind="stable")
              .reset_index(drop=True))
    _write_entry_atomic(path, merged, symbol, date_from, date_to)

    after = detect_gaps(merged["time"].values)
    # A target counts as healed when no post-repair gap starts at its old
    # start. A refetch that only SHORTENS a hole leaves a new, smaller gap at
    # the same start, so it correctly stays in still_open rather than being
    # silently swallowed.
    after_starts = {g["start"] for g in after}
    before_target_starts = {g["start"] for g in targets}
    still_open = [g for g in after if g["start"] in before_target_starts]
    healed = [g for g in targets if g["start"] not in after_starts]
    report.update({"after": after, "healed": healed, "still_open": still_open,
                   "ticks_after": len(merged), "rewritten": True})
    return report


def ensure_all_quality_computed(cache_dir: str = _DEFAULT_CACHE_DIR) -> int:
    """Backfills .quality.json for every already-cached parquet entry that
    doesn't have one yet - normally the sidecar is computed lazily on the
    NEXT load_or_fetch/load_or_fetch_mmap call for that exact window (see
    those functions), so a window fetched before this feature existed, or
    rsync'd in from another machine and never re-loaded here, sits
    silently unexamined until someone happens to load it again. This makes
    the whole existing cache discoverable right now, in one pass - see
    `scripts/patch_tick_gaps.py --scan --force`.

    Reconstructs (symbol, date_from, date_to) from the cache filename (see
    _cache_path) to midnight - matches every real caller in this codebase
    (none fetch a non-midnight window). Returns how many sidecars were
    (re)computed."""
    if not os.path.isdir(cache_dir):
        return 0
    done = 0
    for name in os.listdir(cache_dir):
        m = _CACHE_FILENAME_RE.match(name)
        if not m:
            continue
        path = os.path.join(cache_dir, name)
        if os.path.exists(_quality_path(path)):
            continue
        symbol = m.group(1)
        date_from = datetime.strptime(m.group(2), "%Y-%m-%d")
        date_to = datetime.strptime(m.group(3), "%Y-%m-%d")
        df = pd.read_parquet(path)
        quality = _quality_from_gaps(
            symbol, detect_gaps(df["time"].values, date_from=date_from, date_to=date_to),
            date_from, date_to)
        _write_quality(path, quality)
        _warn_gaps(symbol, quality["gaps"])
        done += 1
    return done


def cached_symbols(cache_dir: str = _DEFAULT_CACHE_DIR) -> list[str]:
    """Distinct symbols that have at least one cached tick window on disk -
    the "has ticks" check for GUI symbol dropdowns (2026-07-14, user
    request: a broker's full tradeable-symbol list must NOT leak into
    those dropdowns for a symbol nobody has fetched ticks for yet). Parses
    filenames only (same _CACHE_FILENAME_RE as every other directory-scan
    helper here) - no parquet reads, so this is cheap enough to call on
    every GUI page load."""
    if not os.path.isdir(cache_dir):
        return []
    symbols = set()
    for name in os.listdir(cache_dir):
        m = _CACHE_FILENAME_RE.match(name)
        if m:
            symbols.add(m.group(1))
    return sorted(symbols)


def scan_gap_reports(cache_dir: str = _DEFAULT_CACHE_DIR, include_verified: bool = False,
                     include_holiday: bool = False) -> list[dict]:
    """Walks every .quality.json sidecar in cache_dir and returns those
    with unresolved holes - the discovery step for `scripts/patch_tick_gaps.py
    --scan`, so an operator doesn't need to already know which symbol/window
    is affected before running the interactive review flow.

    A window a human already reviewed and accepted via mark_verified() is
    skipped by default (include_verified=False) - otherwise a symbol with
    genuine, unfixable gaps (e.g. holiday closures M1 doesn't cover either)
    would show up as "needs review" forever, every single scan.

    include_holiday=False (default) additionally hides gaps TAGGED as
    holiday-adjacent (detect_gaps' "holiday" key) - the routine-closure
    case (metals/indices genuinely close on US holidays). They are still
    recorded in the sidecar and warned about at fetch time; pass
    include_holiday=True to review them here too (an FX pair's
    holiday-adjacent gap can be a REAL missing trading day - the EURCHF
    2025-01-21/MLK incident, 2026-07-19)."""
    out = []
    if not os.path.isdir(cache_dir):
        return out
    for name in os.listdir(cache_dir):
        if not name.endswith(".quality.json"):
            continue
        with open(os.path.join(cache_dir, name), encoding="utf-8") as f:
            q = json.load(f)
        gaps = q.get("gaps") or []
        visible = [g for g in gaps if include_holiday or not g.get("holiday")]
        if visible and (include_verified or not q.get("verified")):
            out.append(q)
    return out


# ---- M1 cross-check + synthetic-tick patch flow (2026-07-11, user request)
# The gap detector above only ever sees OUR tick stream, so it can't tell a
# genuine broker-side outage from a recording gap MT5's own M1 bar history
# doesn't share. This section cross-checks a hole against M1 bars (fetched
# for the SAME window as a normal side effect of the fetch stage, so the
# check is nearly free) and, ONLY on explicit human approval, fills it with
# OHLC-M1 synthetic ticks - the same fallback granularity MT5's own tester
# uses when real ticks aren't available. Deliberately NOT wired into
# load_or_fetch/load_or_fetch_mmap: those run inside unattended optuna
# campaigns where nobody can approve anything interactively. This is a
# manual, one-off maintenance step - see scripts/patch_tick_gaps.py.

def gaps_with_m1_coverage(gaps: list[dict], bars: pd.DataFrame) -> list[dict]:
    """Annotates each gap (see detect_gaps) with how many M1 bars MT5's
    OWN independent bar history has inside it. m1_bars=0 means M1 doesn't
    cover the hole either - almost certainly a genuine broker-side outage,
    not fixable by this flow. bars: mt5_feed.fetch_rates_range(...) output
    ("time" is raw epoch seconds, per that function's docstring)."""
    if bars is None or len(bars) == 0:
        return [dict(g, m1_bars=0) for g in gaps]
    bar_times = pd.to_datetime(bars["time"], unit="s")
    out = []
    for g in gaps:
        lo, hi = pd.Timestamp(g["start"]), pd.Timestamp(g["end"])
        out.append({**g, "m1_bars": int(((bar_times > lo) & (bar_times < hi)).sum())})
    return out


def synthesize_ohlc_ticks(bars: pd.DataFrame, point_size: float,
                           fallback_spread_points: float = 0.0) -> pd.DataFrame:
    """4 synthetic ticks per M1 bar (open, high, low, close, 15s apart
    inside the minute) - the OHLC-M1 granularity MT5's own tester falls
    back to when real ticks aren't available (TESTER_CONCEPT.md's "not
    implemented" table). bars needs time (epoch seconds)/open/high/low/
    close/spread (points, from mt5_feed.fetch_rates_range); a bar's own
    spread is used when present (some brokers leave M1 spread at 0, hence
    the fallback)."""
    rows = []
    for _, bar in bars.iterrows():
        t0 = pd.Timestamp(bar["time"], unit="s")
        spread_pts = bar["spread"] if bar.get("spread") else fallback_spread_points
        spread_price = spread_pts * point_size
        for offset, price in ((0, bar["open"]), (15, bar["high"]), (30, bar["low"]), (45, bar["close"])):
            bid = float(price)
            rows.append({"time": t0 + pd.Timedelta(seconds=offset), "bid": bid, "ask": bid + spread_price})
    return pd.DataFrame(rows, columns=["time", "bid", "ask"])


# Cap on a single synthetic patch (2026-07-13, user request): nothing
# above enforced any UPPER bound on gap size before this - a multi-day or
# multi-week hole with M1 coverage would patch through the same "y/N"
# prompt as a 65-minute daily settlement break, and --yes batch mode would
# apply it with no human look at the size at all. 4 OHLC ticks/bar is a
# crude stand-in for real intrabar movement (see synthesize_ohlc_ticks) -
# fine for bridging a brief IPC hiccup or a short broker outage, but
# fabricating whole days/weeks of "ticks" this way would hand the tester
# entire invented trading sessions (fake volatility, fake stop-outs) under
# the same "real ticks only" label every other window carries. A gap this
# large is a genuine broker-side history hole worth investigating on its
# own terms (exclude the span, or accept it as reduced History Quality%
# like real MT5 does), not something to silently paper over.
_MAX_SYNTHETIC_PATCH_HOURS = 4.0

# Auto-verify ceiling (2026-07-25, USDJPY 2-month-hole incident, core #108
# UPDATE 46): a NON-holiday tick-history hole this large must NEVER be
# silenced by a mark_verified() stamp - not by year_verify_campaign, not by
# a scan, not by assert_data_verified. The incident: year_verify_campaign
# auto-mark_verified()'d a USDJPY window carrying a 1498h (2-month, 23.6%
# bad_data) hole with a bare "genuine broker outage, both platforms see it"
# rule that had NO size threshold - a 1h hiccup and a 2-month blackout were
# accepted identically, and the stamp then hid the hole from scan_gap_reports
# forever. "Both platforms see it" was a TEMPORAL accident (the terminal
# lacked Nov-Dec history that day; the broker has since healed it). A hole
# this size is never acceptable silently: it either heals on a forced
# refetch (tick_doctor --repair) or is a fundamental data defect a human
# must consciously accept via mark_verified(allow_large=True), which also
# stamps accepted_incomplete=True so assert_data_verified lets it through.
# 48h clears any real weekly Fri-Sun closure (~50h is detected and excluded
# as routine anyway) while catching anything month-scale.
_MAX_AUTOVERIFY_HOLE_HOURS = 48.0
# Longest a genuine market closure can plausibly run (Christmas/New Year +
# an adjacent weekend ~82h; 120h gives margin). A holiday-LABELED gap
# longer than this is a data hole the detector mis-tagged by nearest
# holiday to its start, not a real closure - see _auto_review_quality
# (USDCAD 62-day "Thanksgiving" hole, 2026-07-29).
_MAX_HOLIDAY_HOURS = 120.0
# Окно суточного ролловера: короткий технический перерыв брокера на границе
# суток, у которого НЕТ праздничной метки. До 08.08.2026 одна такая дыра на
# 1.1 ч обрушивала авто-разбор целиком: у окна золота 2024-03-01..2024-06-22
# пять дыр из шести были размечены детектором (Good Friday, Memorial Day,
# Juneteenth), а шестая - нет, и каждый фолд приходилось подписывать руками.
# Границы УЗКИЕ намеренно: шире - и в щель пролезет обычный пропуск истории.
_ROLLOVER_MAX_HOURS = 2.5
_ROLLOVER_HOURS = frozenset((21, 22, 23, 0, 1))
# A genuine holiday-EXTENDED weekend (Fri-close + weekend + a holiday Monday,
# or a Thu holiday + Fri bridge + weekend) tops out around 4 days. Anything
# holiday-adjacent but longer than this is not a closure - it's a data defect
# that merely happens to start near a holiday, and must still be caught. Real
# case that forced the distinction: the year-end closures (Fri 2023-12-22 ->
# Tue, ~82h) are legitimate and were human-reviewed, but sit 3 days off
# Christmas so a ±1-day tag missed them - without this they'd be reclassified
# as defects and block the whole FX fleet (core #108 UPDATE 46 follow-up).
_MAX_HOLIDAY_CLOSURE_HOURS = 120.0
# Fri-before-holiday is 3 days off the holiday date; the global detect_gaps
# tag uses ±1 day and its stored value can predate any tolerance change, so
# the ceiling re-evaluates adjacency itself at this wider tolerance rather
# than trusting the sidecar's stored "holiday" key.
_HOLIDAY_CEILING_TOLERANCE_DAYS = 3


class LargeHoleError(RuntimeError):
    """Raised when something tries to accept/verify a window whose largest
    genuine-defect tick-history hole exceeds _MAX_AUTOVERIFY_HOLE_HOURS
    without an explicit human allow_large override - see that constant."""


# The ONLY US-calendar holidays FX genuinely shuts for (multi-day, no ticks):
# the year-end Christmas + New-Year closure. FX TRADES THROUGH every other US
# holiday (MLK/Presidents/Memorial/Thanksgiving/Good-Friday - reduced hours,
# not closed), so a gap near one of those is a REAL missing-data defect, NOT a
# closure - see _tag_known_holiday_gaps' EURCHF-on-MLK note. Recognizing only
# these two is what separates "unfillable, skip it" (AUDCHF Dec-22/29) from
# "real hole, fill it" (an FX gap on MLK).
_FX_CLOSURE_HOLIDAYS = ("Christmas Day", "New Year's Day")


def is_holiday_closure(start, duration_hours: float) -> bool:
    """True if a gap is the genuine year-end FX market closure (Christmas /
    New Year): adjacent within _HOLIDAY_CEILING_TOLERANCE_DAYS to one of
    _FX_CLOSURE_HOLIDAYS AND no longer than a holiday-extended weekend. Such a
    gap has NO ticks (market shut), so a fetch or decoy-EA pass can NEVER fill
    it - the tick manager must SKIP these, not chase them (2026-07-25: AUDCHF's
    decoy polled 0 ticks forever against Dec-22/29 year-end closures the stale
    wide-window quality.json left untagged, since detect_gaps' own +-1-day tag
    misses a Friday-before-holiday start). Checked live off the calendar, so it
    does not depend on a possibly-stale stored 'holiday' tag. Deliberately NOT
    every US holiday: FX trades through the rest, so those gaps are real."""
    if duration_hours > _MAX_HOLIDAY_CLOSURE_HOURS:
        return False
    return market_calendar.nearest_holiday(
        pd.Timestamp(start), _HOLIDAY_CEILING_TOLERANCE_DAYS) in _FX_CLOSURE_HOLIDAYS


def _oversized_non_holiday_gaps(gaps: list[dict]) -> list[dict]:
    """The holes a bare mark_verified() must never silence: genuine DATA
    DEFECTS over the auto-verify ceiling, as opposed to legitimate market
    closures of any recognized kind. A hole is a defect here when it is
    longer than _MAX_AUTOVERIFY_HOLE_HOURS AND is not explained by a holiday-
    extended weekend (holiday-adjacent within _HOLIDAY_CEILING_TOLERANCE_DAYS
    AND no longer than _MAX_HOLIDAY_CLOSURE_HOURS). Holiday adjacency is
    re-checked live (not read from the possibly-stale stored "holiday" tag)
    so the classification is stable regardless of when the sidecar was
    written. Routine weekly/daily breaks never reach here - detect_gaps
    already drops them."""
    out = []
    for g in gaps:
        hours = g.get("duration_hours", 0.0)
        if hours <= _MAX_AUTOVERIFY_HOLE_HOURS:
            continue
        near_holiday = g.get("holiday") or market_calendar.nearest_holiday(
            pd.Timestamp(g["start"]), _HOLIDAY_CEILING_TOLERANCE_DAYS)
        if near_holiday and hours <= _MAX_HOLIDAY_CLOSURE_HOURS:
            continue  # a legitimate holiday-extended weekend closure
        out.append(g)
    return out


def _patch_log_path(cache_dir: str = _DEFAULT_CACHE_DIR) -> str:
    return os.path.join(cache_dir, "PATCH_LOG.md")


def log_synthetic_patch(symbol: str, gap: dict, bars_used: int,
                         cache_dir: str = _DEFAULT_CACHE_DIR, approved_by: str = "user",
                         method: str = "ohlc_m1") -> None:
    """Append-only audit trail (git-tracked despite living under the
    otherwise-gitignored tick_cache/ dir - see .gitignore) of every
    synthetic-tick patch ever applied. The project's "real ticks only"
    claim (TESTER_CONCEPT.md, the core whitepaper) is deliberately broken
    for these specific spans, and that must stay visible forever, not
    buried in a sidecar next to a gitignored cache file."""
    path = _patch_log_path(cache_dir)
    header_needed = not os.path.exists(path)
    with open(path, "a", encoding="utf-8") as f:
        if header_needed:
            f.write(
                "# Tick cache synthetic-patch audit trail\n\n"
                "Append-only. Every entry means a real tick-history hole was filled\n"
                "with OHLC-M1-derived synthetic ticks (scripts/patch_tick_gaps.py) -\n"
                "the affected window is no longer \"real ticks only\" for that span.\n"
                "Cross-reference a symbol's .quality.json sidecar (synthetic_patches)\n"
                "for the structured, per-window form.\n\n"
            )
        # HOW it was filled is part of the record, not decoration. The
        # wording used to be hardcoded to the OHLC-M1 method, so the first
        # cross patch (AUDNZD 2026-08-09) logged itself as "199087 OHLC-M1
        # bar(s) (4 synthetic ticks/bar)" - describing neither the source
        # nor the count correctly. An audit trail that misstates the method
        # is worse than none: it invites exactly the trust it hasn't earned.
        how = (f"{bars_used} OHLC-M1 bar(s) (4 synthetic ticks/bar)"
               if method == "ohlc_m1"
               else f"{bars_used} tick(s) synthesized by {method}")
        f.write(f"- {datetime.now().isoformat(timespec='seconds')} | {symbol} | "
                f"hole {gap['start']}..{gap['end']} ({gap['duration_hours']:.2f}h) | "
                f"filled with {how} | approved by: {approved_by}\n")


def apply_gap_patch(symbol: str, date_from: datetime, date_to: datetime, gap: dict,
                     bars: pd.DataFrame, point_size: float, cache_dir: str = _DEFAULT_CACHE_DIR,
                     approved_by: str = "user", fallback_spread_points: float = 0.0) -> int:
    """Fills ONE approved gap with OHLC-M1 synthetic ticks, merges them
    into the cached parquet entry AND rebuilds its .npy mmap sidecars (so
    a subsequent load_or_fetch_mmap doesn't keep serving pre-patch arrays),
    refreshes .quality.json (bad_data_percent recomputed, gap removed,
    synthetic_ticks_used=True, synthetic_patches appended), and appends to
    PATCH_LOG.md. Returns how many M1 bars were used. Manual/interactive
    use only - see scripts/patch_tick_gaps.py; never called from the
    automatic fetch path.

    Refuses anything longer than _MAX_SYNTHETIC_PATCH_HOURS outright - see
    that constant's docstring. Enforced HERE, not just in the
    patch_tick_gaps.py review flow, so no caller (present or future) can
    synthesize its way around the limit."""
    if gap["duration_hours"] > _MAX_SYNTHETIC_PATCH_HOURS:
        raise ValueError(
            f"gap {gap['start']}..{gap['end']} is {gap['duration_hours']:.1f}h, over the "
            f"{_MAX_SYNTHETIC_PATCH_HOURS:.0f}h synthetic-patch cap - too large to paper over "
            f"with OHLC-M1 ticks; investigate as a genuine broker-side history hole instead"
        )
    lo, hi = pd.Timestamp(gap["start"]), pd.Timestamp(gap["end"])
    bar_times = pd.to_datetime(bars["time"], unit="s")
    in_gap = bars[(bar_times > lo) & (bar_times < hi)]
    if len(in_gap) == 0:
        raise ValueError(f"no M1 bars inside gap {gap['start']}..{gap['end']} - nothing to patch with")

    synthetic = synthesize_ohlc_ticks(in_gap, point_size, fallback_spread_points)

    path = _cache_path(symbol, date_from, date_to, cache_dir)
    df = pd.read_parquet(path)
    # synthetic rows are strictly inside the gap (no real rows there) - no
    # dedupe: a global exact-time drop_duplicates thins same-second real
    # rows elsewhere in the file (see splice_into_gap's note)
    merged = (pd.concat([df, synthetic], ignore_index=True)
              .sort_values("time", kind="stable")
              .reset_index(drop=True))
    merged.to_parquet(path, index=False)

    for suffix, col in _SIDECARS:
        sp = path + suffix
        arr = merged[col].values if col == "time" else merged[col].to_numpy()
        tmp = f"{sp}.{os.getpid()}.tmp"
        with open(tmp, "wb") as f:
            np.save(f, np.ascontiguousarray(arr))
        # accept_winner=False ON PURPOSE: this parquet was just REPAIRED,
        # so an existing sidecar held open by a reader is stale data, not
        # an equivalent copy of ours. Silently keeping it would leave the
        # mmap layer describing the pre-repair file.
        _replace_or_accept_winner(tmp, sp, accept_winner=False)

    remaining = detect_gaps(merged["time"].values, date_from=date_from, date_to=date_to)
    quality = _quality_from_gaps(symbol, remaining, date_from, date_to)
    prior_patches = []
    qp = _quality_path(path)
    if os.path.exists(qp):
        with open(qp, encoding="utf-8") as f:
            prior_patches = json.load(f).get("synthetic_patches", [])
    quality["synthetic_ticks_used"] = True
    quality["synthetic_patches"] = prior_patches + [{
        "start": gap["start"], "end": gap["end"], "bars_used": len(in_gap), "method": "ohlc_m1",
        "applied_at": datetime.now().isoformat(timespec="seconds"), "approved_by": approved_by,
    }]
    _write_quality(path, quality)

    log_synthetic_patch(symbol, gap, len(in_gap), cache_dir, approved_by)
    return len(in_gap)


# Cross-synthesis staleness guard (2026-08-09). NOT an hour cap, on
# purpose: what makes a synthesized cross tick trustworthy is not how long
# the hole is but whether BOTH legs were actually trading at that instant.
# A leg that has gone quiet turns forward-fill into invention, which is
# exactly what _MAX_SYNTHETIC_PATCH_HOURS exists to prevent for the OHLC
# method. Here the same protection is expressed as a measurable property
# of the source data instead of a number of hours.
_CROSS_MAX_STALENESS_SEC = 60.0


def synthesize_cross_ticks(a: np.ndarray, b: np.ndarray, lo: pd.Timestamp,
                           hi: pd.Timestamp,
                           max_staleness_sec: float = _CROSS_MAX_STALENESS_SEC
                           ) -> tuple[pd.DataFrame, dict]:
    """Rebuild a cross from its two REAL legs: X = A / B.

    Why this is a different animal from synthesize_ohlc_ticks. That one
    invents four points per minute because nothing real is left; this one
    computes an identity on two live tick streams. AUDNZD's missing Monday
    (2026-02-23) is missing only as a QUOTE - AUD and NZD both traded that
    day, 78,072 and 153,774 ticks respectively.

    Sides are crossed, not averaged, because a client pays both spreads:
        bid = A.bid / B.ask      (sell A for USD, buy B with USD)
        ask = A.ask / B.bid
    Measured against 118,176 real AUDNZD ticks on the adjacent Friday:
    median mid error 0.15 pips, 95th pct 0.55, correlation 0.99974, and
    the synthesized spread runs 1.28x WIDER than the broker's real cross
    quote. That bias is deliberate and welcome - a grid pays the spread on
    every entry, so overstating it makes results pessimistic, never
    flattering.

    Returns (ticks, stats). Instants where either leg has been silent
    longer than max_staleness_sec produce NO tick: the hole stays a hole
    rather than becoming invention, and stats says how much was covered.
    """
    union = np.union1d(a["time_msc"], b["time_msc"])
    lo_ms = int(lo.value // 10**6)
    hi_ms = int(hi.value // 10**6)
    union = union[(union > lo_ms) & (union < hi_ms)]
    if union.size == 0:
        return pd.DataFrame(columns=["time", "bid", "ask"]), {"made": 0, "skipped_stale": 0}

    ia = np.searchsorted(a["time_msc"], union, side="right") - 1
    ib = np.searchsorted(b["time_msc"], union, side="right") - 1
    have = (ia >= 0) & (ib >= 0)

    stale_ms = max_staleness_sec * 1000.0
    fresh = np.zeros_like(have)
    fresh[have] = ((union[have] - a["time_msc"][ia[have]] <= stale_ms) &
                   (union[have] - b["time_msc"][ib[have]] <= stale_ms))
    keep = have & fresh
    skipped = int((~keep).sum())

    t, ia, ib = union[keep], ia[keep], ib[keep]
    bid = a["bid"][ia] / b["ask"][ib]
    ask = a["ask"][ia] / b["bid"][ib]

    # EXACTLY the cache's schema - time/bid/ask, time as datetime64[ns] at
    # millisecond resolution. The cached parquet carries no volume/flags
    # columns at all, so there is nothing here that could pass a broker
    # flag off as belonging to a synthesized tick. Emitting extra columns
    # is not merely wasteful: concat would widen the file and the sort in
    # apply_cross_patch dies outright on mixed int/Timestamp times (which
    # is exactly how the first attempt failed, before it wrote anything).
    out = pd.DataFrame({
        "time": pd.to_datetime(t.astype("int64"), unit="ms"),
        "bid": bid,
        "ask": ask,
    })
    return out, {"made": int(t.size), "skipped_stale": skipped}


def apply_cross_patch(symbol: str, date_from: datetime, date_to: datetime,
                      gap: dict, leg_a: str, leg_b: str,
                      a_ticks: np.ndarray, b_ticks: np.ndarray,
                      cache_dir: str = _DEFAULT_CACHE_DIR,
                      approved_by: str = "user", redo: bool = False) -> dict:
    """Fill ONE approved gap with cross-synthesized ticks from two legs.

    Deliberately a SEPARATE entry point from apply_gap_patch, and it does
    NOT relax _MAX_SYNTHETIC_PATCH_HOURS - that cap guards the OHLC-M1
    method and stays where the user put it on 2026-07-13. The reasoning
    behind it ("4 ticks/bar is a crude stand-in for real intrabar
    movement") simply does not describe this method, so this path carries
    its own, stricter-in-kind guard: every tick must be backed by fresh
    ticks from BOTH legs (see _CROSS_MAX_STALENESS_SEC).

    The window is marked exactly as loudly as an OHLC patch -
    synthetic_ticks_used=True, an entry in synthetic_patches with
    method="cross:<A>/<B>", and a line in PATCH_LOG.md. Downstream every
    result card computed on this window carries the warning. A patch this
    project cannot see is worse than the hole it replaces.
    """
    lo, hi = pd.Timestamp(gap["start"]), pd.Timestamp(gap["end"])
    synthetic, stats = synthesize_cross_ticks(a_ticks, b_ticks, lo, hi)
    if stats["made"] == 0:
        raise ValueError(f"no cross ticks could be built for {gap['start']}..{gap['end']} - "
                         f"legs {leg_a}/{leg_b} have nothing fresh inside the hole")

    path = _cache_path(symbol, date_from, date_to, cache_dir)

    # NOT IDEMPOTENT BY ACCIDENT - made idempotent on purpose (2026-08-09).
    # The first run of this function filled the hole; a second run, fed the
    # SAME span by a stale tick_doctor report, concatenated a full second
    # copy: 408,400 rows where 209,313 belonged, 199,087 exact duplicates.
    # Nothing warned, because appending to a tick file is a normal thing to
    # do. So a span that already carries a cross patch is refused unless
    # the caller explicitly asks to redo it.
    #
    # redo deletes every row strictly inside the hole first. That is safe
    # here and ONLY here: a hole is by definition a span with no real
    # ticks, so everything inside it is ours. It is NOT the forbidden
    # global exact-time dedupe, which thins genuine same-millisecond rows
    # elsewhere in the file (see splice_into_gap).
    qp_pre = _quality_path(path)
    if os.path.exists(qp_pre):
        with open(qp_pre, encoding="utf-8") as f:
            for prev in (json.load(f).get("synthetic_patches") or []):
                if prev.get("start") == gap["start"] and not redo:
                    raise ValueError(
                        f"{symbol} {gap['start']} уже залатан методом "
                        f"{prev.get('method')} ({prev.get('ticks_made')} тиков). "
                        f"Повторное применение УДВОИТ строки. Нужен redo=True, "
                        f"чтобы снести прежнюю заплатку и положить новую.")

    df = pd.read_parquet(path)
    if redo:
        inside = (df["time"] > lo) & (df["time"] < hi)
        if int(inside.sum()):
            df = df[~inside].reset_index(drop=True)
    merged = (pd.concat([df, synthetic], ignore_index=True)
              .sort_values("time", kind="stable")
              .reset_index(drop=True))
    merged.to_parquet(path, index=False)

    for suffix, col in _SIDECARS:
        sp = path + suffix
        arr = merged[col].values if col == "time" else merged[col].to_numpy()
        tmp = f"{sp}.{os.getpid()}.tmp"
        with open(tmp, "wb") as f:
            np.save(f, np.ascontiguousarray(arr))
        _replace_or_accept_winner(tmp, sp, accept_winner=False)

    remaining = detect_gaps(merged["time"].values, date_from=date_from, date_to=date_to)
    quality = _quality_from_gaps(symbol, remaining, date_from, date_to)
    prior = []
    qp = _quality_path(path)
    if os.path.exists(qp):
        with open(qp, encoding="utf-8") as f:
            prior = json.load(f).get("synthetic_patches", [])
    quality["synthetic_ticks_used"] = True
    # при redo прежняя запись про ЭТУ дыру заменяется, а не дублируется:
    # в файле теперь одна заплатка, и в отчёте должна быть одна
    prior = [x for x in prior if x.get("start") != gap["start"]]
    quality["synthetic_patches"] = prior + [{
        "start": gap["start"], "end": gap["end"],
        "method": f"cross:{leg_a}/{leg_b}",
        "ticks_made": stats["made"], "instants_skipped_stale": stats["skipped_stale"],
        "applied_at": datetime.now().isoformat(timespec="seconds"),
        "approved_by": approved_by,
    }]
    _write_quality(path, quality)

    log_synthetic_patch(symbol, gap, stats["made"], cache_dir, approved_by,
                        method=f"cross:{leg_a}/{leg_b}")
    return stats


class CacheMiss(RuntimeError):
    """Raised instead of falling back to mt5_feed when require_cache=True -
    the MetaTrader5 Python package doesn't exist on Linux (MT5 is a Windows
    application), so a remote compute-only worker (see python_bridge/remote/)
    must never even TRY to import mt5_feed - a clear, immediate error here
    beats an ImportError three frames deep the first time a cache entry
    the sync step forgot to ship turns up missing."""


# --- broker dimension (Tick Manager spec §1, 2026-07-19) -----------------
# The tick base is being made broker-separated. Migration constraint: the
# ENTIRE existing cache was fetched from one broker server, and campaigns
# run against the flat layout - so the DEFAULT broker keeps resolving to
# the flat cache_dir unchanged (zero disk churn, zero behavior change for
# every existing caller), while any OTHER broker gets its own subdirectory
# tick_cache/<broker_server>/. Physically re-homing the legacy files under
# BrokerR-ECN/ is a later, deliberate migration step (spec §1) - not a
# side effect of importing this module.
_DEFAULT_BROKER = "BrokerR-ECN"
_active_broker = _DEFAULT_BROKER


def set_active_broker(broker_server: str) -> None:
    """Selects which broker's tick base subsequent cache operations use.
    Consumers honoring the Tick Manager's broker menu call this (or pass
    explicit cache dirs) - ticks of different brokers must never mix."""
    global _active_broker
    _active_broker = broker_server or _DEFAULT_BROKER


def get_active_broker() -> str:
    return _active_broker


def broker_cache_dir(cache_dir: str = _DEFAULT_CACHE_DIR, broker: str | None = None) -> str:
    b = broker or _active_broker
    if b == _DEFAULT_BROKER:
        return cache_dir  # legacy flat layout (see migration note above)
    d = os.path.join(cache_dir, b)
    os.makedirs(d, exist_ok=True)
    return d


def _cache_path(symbol: str, date_from: datetime, date_to: datetime, cache_dir: str) -> str:
    key = f"{symbol}_{date_from.isoformat()}_{date_to.isoformat()}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return os.path.join(broker_cache_dir(cache_dir),
                        f"{symbol}_{date_from.date()}_{date_to.date()}_{digest}.parquet")


# Cross-PROCESS fetch lock (2026-07-13, user request): the module docstring
# above has always promised "fetch EXACTLY ONCE", but nothing enforced that
# under real concurrency - AdaptiveScheduler dispatches each local job as
# its OWN subprocess, so N jobs racing a cache MISS for the same window each
# independently called mt5_feed.fetch_ticks_range, hammering the same MT5
# IPC connection and writing the same destination file concurrently (a real
# risk caught live, 2026-07-13, before it actually happened - a 2503-card
# batch on a fresh 2022-06-today window would have started ~14 concurrent
# fetches of the same range). A threading.Lock is useless here (separate
# processes, not threads) - this uses an atomic file-create as the lock
# (O_CREAT|O_EXCL fails if the file already exists, on both Windows and
# POSIX), with a staleness timeout in case a fetching process dies without
# cleaning up (crash, kill -9, power loss - see [[nevod_power_failsafe]]-
# style incidents this project has already hit for real).
_FETCH_LOCK_STALE_SEC = 1800.0  # longer than any single mt5_feed chunk should ever take
_FETCH_LOCK_POLL_SEC = 2.0


def _try_acquire_fetch_lock(lock_path: str) -> bool:
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        return True
    except FileExistsError:
        try:
            if time.time() - os.path.getmtime(lock_path) > _FETCH_LOCK_STALE_SEC:
                os.remove(lock_path)  # abandoned by a dead process - reclaim
                return _try_acquire_fetch_lock(lock_path)
        except OSError:
            pass  # lost the race to remove/recreate, or it just got removed by the real owner - fall through to waiting
        return False


def _clamp_future(date_to: datetime) -> datetime:
    """If date_to is past now(), clamp it - but to the start of the CURRENT
    DAY, not a raw datetime.now() call. Two jobs racing the same nominal
    window (e.g. N concurrent complete_cards_batch.py workers, all passed
    date_to=today) would otherwise each compute a microsecond-precision
    "now" a few milliseconds apart, giving each its OWN cache key
    (_cache_path hashes date_to.isoformat()) and defeating the fetch lock's
    whole point - every job would think it's the first to ask and fetch/
    lock independently.

    Originally rounded to the current HOUR, not the day - too fine in
    practice: a cache warmed locally then scp'd to FARMNODE (require_cache=True
    there, no fetch fallback) missed the moment the wall clock crossed into
    the next hour between the two steps (caught live, 2026-07-13, running
    the actual wide-window batch). Day-granularity means "pre-warm earlier
    today, launch the batch later today" always agrees, at the cost of up
    to ~24h of staleness right at the edge - negligible against a grace
    window measured in weeks and a tested range measured in years.

    KNOWN INTERACTION with supervisor_worker.run_one_trial's
    grace_period_days (2026-07-16, real incident, not a synthetic-test
    artifact - AUDCHF failed mid-pilot_new_symbols_wide.py with a live
    copy_ticks_range error after running for hours): grace pushes
    fetch_date_to = date_to + grace_period_days BEFORE this clamp runs, so
    a caller using grace>0 across a long-running process gets a
    fetch_date_to that silently advances by exactly one day every time the
    wall clock crosses midnight between two calls with the IDENTICAL
    nominal date_to/grace arguments. This is not a bug in either mechanism
    - grace is defined relative to "now" and this clamp's day-granularity
    is the documented tradeoff above - but the two were never checked
    together. load_or_fetch()'s covering-window fallback (fixed the same
    session) neutralizes most of the practical harm: as long as some
    already-cached WIDER window still covers the drifted, narrower
    request, it's served from cache with no live fetch at all. The
    residual case - a genuinely first-time fetch whose exact upper bound
    depends on which calendar day you happened to call on - is grace
    working exactly as defined, not a defect. Workaround used for the
    pilot: GRACE_PERIOD_DAYS=0 (skip the whole mechanism when a script
    doesn't need to judge still-open cycles fairly)."""
    now = datetime.now()
    if date_to <= now:
        return date_to
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _wait_for_fetch_lock(lock_path: str, result_path: str) -> bool:
    """Polls until the lock holder finishes (lock file gone) or goes stale.
    Returns True if result_path now exists (the holder succeeded - caller
    should just read it), False if the wait gave up (holder failed/crashed
    without producing a result, or went stale) - caller should try to
    acquire the lock itself and fetch."""
    deadline = time.time() + _FETCH_LOCK_STALE_SEC
    while os.path.exists(lock_path) and time.time() < deadline:
        time.sleep(_FETCH_LOCK_POLL_SEC)
    return os.path.exists(result_path)


def _replace_or_accept_winner(tmp: str, path: str, attempts: int = 5,
                              accept_winner: bool = True) -> None:
    """os.replace(tmp, path), tolerating a LOST RACE on Windows.

    Real incident 2026-08-06: six local kamikaze processes started at once
    on a window that was not cached yet. Each sliced it independently and
    each called os.replace onto the same destination - correct by design,
    since the sliced content is deterministic (same window, same hash), and
    the comment on the caller says as much: "each replace is valid".

    That reasoning is POSIX reasoning. On Windows, replacing a file that
    another process currently holds open fails with PermissionError
    (WinError 5), so the moment the first writer published its file and
    started READING it, every other writer died on the rename. Three of the
    six runs were lost silently - empty stdout logs, the traceback only in
    a separate .err file nobody was tailing. This is exactly why the farm
    (ext4, rename-over-open works) had never shown the bug.

    Losing this race is SUCCESS, not failure: the winner's file is what we
    would have written. So on a permission error, if the destination now
    exists and is non-empty, drop our tmp and return. Retries cover the
    narrow window where the winner has not finished publishing yet.
    A destination that never appears re-raises - a genuine permission
    problem must still be loud.

    accept_winner=False for destinations where the existing file is NOT
    equivalent to ours - a repaired parquet's sidecars, say. There,
    "someone else holds it open" means a STALE file would survive next to
    freshly repaired data, so we retry and then fail loudly instead.
    """
    for i in range(attempts):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if accept_winner and os.path.exists(path) and os.path.getsize(path) > 0:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                return
            if i == attempts - 1:
                raise
            time.sleep(0.5 * (i + 1))


def load_or_fetch(symbol: str, date_from: datetime, date_to: datetime,
                   cache_dir: str = _DEFAULT_CACHE_DIR, require_cache: bool = False,
                   progress_cb=None) -> pd.DataFrame:
    """Returns the cached DataFrame if present on disk; otherwise fetches
    via mt5_feed.fetch_ticks_range (which itself chunks very long ranges -
    see its docstring), writes it to cache, and returns it. Caller is
    responsible for having already called mt5_feed.connect() if a fetch
    might be needed - loading a cache hit never touches MT5 at all.

    require_cache=True raises CacheMiss instead of ever importing mt5_feed -
    for a remote/Linux worker where MetaTrader5 isn't installable at all.

    date_to is clamped to now() (2026-07-13): a caller's grace_period_days
    lookback (run_one_trial's "let a still-open grid close naturally"
    mechanism - see its own docstring) is added to date_to BEFORE reaching
    here, and if date_to is already "today" that pushes the request into
    the future, which MT5's copy_ticks_range has no data for and fails on
    (found live running the Картотека bulk action with date_to=today).
    This is a hard physical limit, not a design tradeoff - the grace
    mechanism still gives its FULL lookback for any date_to in the past;
    it only has nothing left to give right at the present moment, which is
    correct (there is no "future" to fetch), not a bug in the clamp."""
    date_to = _clamp_future(date_to)
    os.makedirs(cache_dir, exist_ok=True)
    path = _cache_path(symbol, date_from, date_to, cache_dir)

    if os.path.exists(path) and _parquet_ok(path):
        df = pd.read_parquet(path)
        if not os.path.exists(_quality_path(path)):
            quality = _quality_from_gaps(
                symbol, detect_gaps(df["time"].values, date_from=date_from, date_to=date_to),
                date_from, date_to)
            _write_quality(path, quality)
            _warn_gaps(symbol, quality["gaps"])
        return df

    # 2026-07-16 fix: the covering-window fallback used to only run when
    # require_cache=True (the remote/Linux worker path) - the LOCAL worker
    # path (require_cache=False, what run_one_trial/supervisor_worker.py
    # always uses) went straight to a live MT5 fetch on ANY exact-hash
    # miss, even when an already-cached WIDER window fully covered the
    # request (e.g. a grace-period tail pushing date_to one day past a
    # manually-imported window's own end - a byte-for-byte different cache
    # key from date_to alone). Real incident: a manually-CSV-imported
    # symbol's exact-window cache missed by ONE DAY, so instead of slicing
    # the already-cached ~4-year parquet, this fell through to attempting
    # a full ~4-year LIVE re-fetch from MT5 - the actual cause of a
    # 90-minute/8.9GB-peak-memory single trial and the terminal appearing
    # to "degrade" afterward (a real live fetch that size is exactly what
    # would do that - not a broken terminal). Checking for a covering
    # window BEFORE ever considering a live fetch, regardless of
    # require_cache, closes this for both worker types - require_cache's
    # own behavior (raise CacheMiss instead of fetching) still applies
    # once no covering window exists either.
    covering_path = _find_covering_window(symbol, date_from, date_to, cache_dir)
    if covering_path is not None:
        wide_df = pd.read_parquet(covering_path)
        df = wide_df[(wide_df["time"] >= date_from) & (wide_df["time"] <= date_to)].reset_index(drop=True)
        # materialize under the EXACT hash path too, same as a real fetch would -
        # every later call (this run or a future one) hits the fast exact-match
        # branch above, and window_checksum()/tick_cache_sha256 provenance works
        # normally on this window from now on. ATOMIC tmp+replace is mandatory
        # here (2026-07-27, EURUSD kopilka campaign burn): 12 concurrent
        # workers all took this branch for the same fresh window and wrote the
        # final path directly - the interleaved writes left a footer-less
        # parquet, and _remote_preflight shipped a 10MB torn snapshot of it to
        # FARMNODE, which then failed 177 trials in a row. With tmp+replace every
        # observer sees either nothing or a complete file (the N-way duplicate
        # slicing work remains - wasteful but harmless, each replace is valid).
        # КЛАПАН ДЛЯ КАМПАНИЙ С ТЫСЯЧЕЙ ОКОН (08.09.2026). Материализация среза
        # окупается, когда окон десяток: каждый следующий прогон бьёт в точное
        # попадание. На марафоне дневных стартов она смертельна - 470 срезов по
        # 334 МБ за час довели /data до 100%, а том, заполненный до нуля, этот
        # проект уже терял (T-250). NEVOD_NO_SLICE_CACHE=1 отдаёт срез в памяти и
        # не оставляет файла; window_checksum в этом случае называет покрывающее
        # окно, то есть провенанс слабее, но НЕ молчит.
        if os.environ.get("NEVOD_NO_SLICE_CACHE") == "1":
            return df
        tmp = f"{path}.{os.getpid()}.tmp"
        try:
            df.to_parquet(tmp, index=False)
            _replace_or_accept_winner(tmp, path)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        quality = _quality_from_gaps(
            symbol, detect_gaps(df["time"].values, date_from=date_from, date_to=date_to),
            date_from, date_to)
        _write_quality(path, quality)
        _warn_gaps(symbol, quality["gaps"])
        return df

    if require_cache:
        raise CacheMiss(f"no cached ticks for {symbol} {date_from}..{date_to} (or any wider "
                         f"covering window) in {cache_dir} - sync the cache from a machine "
                         f"with MT5 access first")

    lock_path = path + ".fetching"
    if not _try_acquire_fetch_lock(lock_path):
        if _wait_for_fetch_lock(lock_path, path):
            return pd.read_parquet(path)
        # holder crashed/timed out without producing a result - try to become the fetcher ourselves
        if not _try_acquire_fetch_lock(lock_path):
            if os.path.exists(path):  # a third process won the retry and already finished
                return pd.read_parquet(path)
            raise RuntimeError(f"tick_cache: could not acquire fetch lock for {symbol} {date_from}..{date_to} "
                                f"after the previous holder went stale ({lock_path})")

    try:
        from . import mt5_feed
        df = mt5_feed.fetch_ticks_range(symbol, date_from, date_to, progress_cb=progress_cb)
        gaps = detect_gaps(df["time"].values, date_from=date_from, date_to=date_to)
        if gaps:
            df, gaps = _attempt_topup(symbol, df, gaps, date_from, date_to)
        df.to_parquet(path, index=False)
        quality = _quality_from_gaps(symbol, gaps, date_from, date_to)
        _write_quality(path, quality)
        _warn_gaps(symbol, quality["gaps"])
        return df
    finally:
        try:
            os.remove(lock_path)
        except OSError:
            pass


def is_cached(symbol: str, date_from: datetime, date_to: datetime, cache_dir: str = _DEFAULT_CACHE_DIR) -> bool:
    return os.path.exists(_cache_path(symbol, date_from, date_to, cache_dir))


#: имя клапана, отключающего материализацию среза покрывающего окна
NO_SLICE_CACHE_ENV = "NEVOD_NO_SLICE_CACHE"


def window_checksum_of_path(path: str) -> str | None:
    """SHA-256 байтов КОНКРЕТНОГО файла кэша, с тем же сайдкаром-кэшем.
    Вынесено 08.09, чтобы срез без своего файла мог назвать покрывающее окно."""
    if not os.path.exists(path):
        return None
    st = os.stat(path)
    stamp = f"{st.st_size}:{st.st_mtime_ns}"
    side = path + ".sha256"
    try:
        with open(side, encoding="ascii") as fh:
            got_stamp, got_digest = fh.read().split(chr(10), 1)
        if got_stamp == stamp and got_digest.strip():
            return got_digest.strip()
    except (OSError, ValueError):
        pass
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    digest = h.hexdigest()
    tmp = f"{side}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="ascii") as fh:
            fh.write(stamp + chr(10) + digest)
        os.replace(tmp, side)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return digest


def window_checksum(symbol: str, date_from: datetime, date_to: datetime,
                     cache_dir: str = _DEFAULT_CACHE_DIR) -> str | None:
    """SHA-256 of the cached parquet file's bytes for this exact
    (symbol, date_from, date_to) window - None if this window was never
    fetched. This is the "which exact tick bytes" half of checklist item 8
    (2026-07-13, user request): provenance.engine_fingerprint() already
    proves WHICH CODE a result was computed with; this proves WHICH TICK
    DATA. Meant to be attached to a run_one_trial() result as
    "tick_cache_sha256" and carried onto the catalog test_run entry, so
    the master (who owns the canonical tick_cache/ directory) can later
    recompute this same checksum on ITS OWN copy of the window and compare
    - see verify_window_checksum(). A mismatch means the worker computed
    against different bytes than the master's canonical dataset (stale
    sync, corrupted transfer, or a different fetch entirely), independent
    of whether the worker's code fingerprint or HMAC checks out.

    CACHED to a `<path>.sha256` sidecar (task #85, 2026-07-17): a
    campaign's window is fetched once but this is called on EVERY trial
    - each trial is its own subprocess (AdaptiveScheduler/optuna), so an
    in-memory cache can't help; a full-file re-hash of a multi-GB parquet
    on every single trial was pure waste. The sidecar stores
    "size:mtime_ns\ndigest" - a stat() (cheap) tells us whether the
    parquet was rewritten since the digest was cached, so a re-fetch of
    the same (symbol, window) transparently invalidates it without any
    write-path call site needing to know about this cache. Written
    atomically (tmp + os.replace, matching every other sidecar in this
    module) so a racing trial can't observe a half-written stamp."""
    date_to = _clamp_future(date_to)
    path = _cache_path(symbol, date_from, date_to, cache_dir)
    if not os.path.exists(path):
        # СРЕЗ БЕЗ ФАЙЛА (клапан NEVOD_NO_SLICE_CACHE, 08.09.2026): точного окна на
        # диске нет и не будет, но байты, из которых оно вырезано, названы точно.
        # Возвращаем сумму ПОКРЫВАЮЩЕГО окна с границами среза и явным префиксом,
        # чтобы никто не принял её за сумму точного окна. Молчаливое None здесь
        # было бы потерей провенанса ровно в том месте, где он и нужен.
        cov = _find_covering_window(symbol, date_from, date_to, cache_dir)
        if cov is None:
            return None
        base = window_checksum_of_path(cov)
        if not base:
            return None
        return "covering:%s:%s..%s" % (base, date_from.date().isoformat(),
                                       date_to.date().isoformat())
    st = os.stat(path)
    stamp = f"{st.st_size}:{st.st_mtime_ns}"
    sidecar = path + ".sha256"
    if os.path.exists(sidecar):
        with open(sidecar, encoding="utf-8") as f:
            cached = f.read().strip()
        cached_stamp, _, cached_digest = cached.partition("\n")
        if cached_stamp == stamp and cached_digest:
            return cached_digest
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest()
    tmp = f"{sidecar}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(f"{stamp}\n{digest}")
    # deterministic content (same file -> same digest), so losing the race
    # to a concurrent worker is success
    _replace_or_accept_winner(tmp, sidecar)
    return digest


def verify_window_checksum(symbol: str, date_from: datetime, date_to: datetime,
                            claimed_sha256: str | None, cache_dir: str = _DEFAULT_CACHE_DIR) -> bool:
    """The master-side half of checklist item 8: True only if a worker's
    claimed tick_cache_sha256 matches what THIS machine's own tick_cache/
    actually contains for the same window right now. False for a missing
    claim (nothing to compare) or a window this machine hasn't got cached
    at all - an absent local cache entry is not proof of anything, and
    silently returning True here would defeat the whole point of the
    check."""
    if not claimed_sha256:
        return False
    actual = window_checksum(symbol, date_from, date_to, cache_dir)
    return actual is not None and actual == claimed_sha256


# ---- Manual MT5 export import (2026-07-13, user request) ------------------
# The 2026-07-13 tick-thinning incident's real fix, generalized into a
# permanent tool: copy_ticks_range() cannot be trusted unverified for a
# wide historical window (see docs/ARCHITECTURE.md §5.9 for the full
# chronology - the exact broker/terminal-side mechanism was never
# conclusively pinned down, only that it happens). The user's own
# conclusion: prefer a MANUAL export via MT5's own History Center (Tools >
# History Center > Export Ticks), with the requested date range
# deliberately OVERLAPPING already-good neighboring months (so a
# truncation, if the export hits one, shows up as a detectable gap at the
# overlap boundary instead of silently creating a new hole), then import
# that .csv into tick_cache/ - this section is that import tool, not a
# one-off rescue script.

def parse_mt5_csv_export(path: str) -> pd.DataFrame:
    """Parses a tick .csv exported via MT5's History Center (Export Ticks).
    Tab-separated, header row <DATE>/<TIME>/<BID>/<ASK>/<LAST>/<VOLUME>/
    <FLAGS>; a real tick often only carries ONE side (bid OR ask) - the
    other is blank on that row and forward-filled from the last row that
    HAD it (matches how a real tick stream updates just the side that
    moved - the FLAGS column's TICK_FLAG_BID/TICK_FLAG_ASK bits say the
    same thing but forward-fill alone is sufficient and doesn't need the
    flags decoded). Returns columns (time, bid, ask), sorted, with any row
    still missing a side after forward-fill dropped (only possible at the
    very start of the file, before either side has ever been seen)."""
    df = pd.read_csv(
        path, sep="\t", usecols=["<DATE>", "<TIME>", "<BID>", "<ASK>"],
        dtype={"<DATE>": str, "<TIME>": str},
    )
    df["time"] = pd.to_datetime(df["<DATE>"] + " " + df["<TIME>"], format="%Y.%m.%d %H:%M:%S.%f")
    df["bid"] = df["<BID>"].ffill()
    df["ask"] = df["<ASK>"].ffill()
    df = df[["time", "bid", "ask"]].dropna().reset_index(drop=True)
    return df.sort_values("time").reset_index(drop=True)


def import_csv_export(symbol: str, csv_path: str, date_from: datetime, date_to: datetime,
                       source_utc_offset_hours: float,
                       expected_broker_utc_offset_hours: float | None = None,
                       cache_dir: str = _DEFAULT_CACHE_DIR) -> dict:
    """Imports a manually-exported MT5 tick .csv into the (symbol,
    date_from, date_to) cache entry, REPLACING whatever that cache
    currently has for the calendar span the CSV actually covers (trusting
    the fresh manual export over the existing cache for that overlap) and
    leaving everything outside the CSV's span untouched. Works whether or
    not a cache entry already exists yet - an absent one is treated as
    empty. Recomputes and writes the quality sidecar over the FULL merged
    range afterward, same as every other write path in this module.

    source_utc_offset_hours: TLAP T10 (2026-07-18) - a REQUIRED, explicit
    parameter, no default, mirroring economic_events.py's own
    broker_utc_offset_hours discipline ("never a silent assumption").
    Every tick this project fetches directly through the MetaTrader5
    python module is already broker-SERVER time by construction - a
    manually-exported CSV from a DIFFERENT source (Dukascopy, another
    broker's export, etc.) may not be, and there is no way to detect that
    from the file's own timestamps alone (a plain HH:MM:SS column carries
    no timezone). Recorded into the quality sidecar (source_utc_offset_
    hours) so it survives past this one import call and is visible to
    later gap/scheduler-mismatch debugging, instead of being silently
    lost the moment this function returns.

    expected_broker_utc_offset_hours: if the caller knows what offset
    THIS broker/window combination should be (it is not a single global
    constant project-wide - DST moves it seasonally, and it is broker-
    specific), passing it here turns a source/broker mismatch into a
    loud, returned warning instead of a silent multi-hour misalignment of
    every IntraDay*/TradeStart*/TradeEnd* scheduler field against the
    imported ticks. None (the default) means "not checked, offset only
    recorded" - still strictly better than the pre-T10 state where the
    offset was neither recorded nor checkable at all.

    Returns {"total_ticks", "csv_ticks", "csv_span", "gaps",
    "bad_data_percent", "source_utc_offset_hours", "utc_offset_warning"}
    - a caller-friendly summary instead of the raw DataFrame, since the
    whole point of this path is a human reviewing the result before
    trusting it further (e.g. before syncing to a remote worker - see
    scripts/import_tick_csv.py's --sync-to)."""
    date_to = _clamp_future(date_to)
    path = _cache_path(symbol, date_from, date_to, cache_dir)

    csv_df = parse_mt5_csv_export(csv_path)
    if csv_df.empty:
        raise ValueError(f"{csv_path} parsed to zero usable ticks - nothing to import")
    csv_start, csv_end = csv_df["time"].iloc[0], csv_df["time"].iloc[-1]

    if os.path.exists(path):
        existing = pd.read_parquet(path)
        existing = existing[(existing["time"] < csv_start) | (existing["time"] > csv_end)]
        merged = pd.concat([existing, csv_df], ignore_index=True)
    else:
        merged = csv_df
    # full-row dedupe only (double-import protection): subset="time" would
    # collapse distinct same-second ticks - see splice_into_gap's note
    merged = merged.drop_duplicates().sort_values("time", kind="stable").reset_index(drop=True)

    os.makedirs(cache_dir, exist_ok=True)
    merged.to_parquet(path, index=False)
    for suffix, _ in _SIDECARS:  # stale mmap sidecars would silently keep serving pre-import data
        try:
            os.remove(path + suffix)
        except OSError:
            pass

    gaps = detect_gaps(merged["time"].values, date_from=date_from, date_to=date_to)
    quality = _quality_from_gaps(symbol, gaps, date_from, date_to)
    quality["source_utc_offset_hours"] = source_utc_offset_hours
    _write_quality(path, quality)
    _warn_gaps(symbol, quality["gaps"])

    utc_offset_warning = None
    if (expected_broker_utc_offset_hours is not None
            and source_utc_offset_hours != expected_broker_utc_offset_hours):
        utc_offset_warning = (
            f"{symbol}: imported CSV's source_utc_offset_hours={source_utc_offset_hours} does not "
            f"match the expected broker offset {expected_broker_utc_offset_hours} - IntraDay*/"
            f"TradeStart*/TradeEnd* scheduler fields will be evaluated against the WRONG wall-clock "
            f"hour for these ticks unless this is corrected."
        )
        print(f"[tick_cache] WARNING: {utc_offset_warning}", flush=True)

    return {
        "total_ticks": len(merged),
        "csv_ticks": len(csv_df),
        "csv_span": (csv_start.isoformat(), csv_end.isoformat()),
        "gaps": len(gaps),
        "bad_data_percent": quality["bad_data_percent"],
        "source_utc_offset_hours": source_utc_offset_hours,
        "utc_offset_warning": utc_offset_warning,
    }


# ---- M5 tick_volume cross-check (2026-07-13, user request) ----------------
# Built directly out of the tick-thinning incident (docs/ARCHITECTURE.md
# §5.9): every retry/stability-check tried during that incident failed
# because they all shared the SAME failure mode as the thing they were
# checking - a "stable" count from copy_ticks_range() turned out not to
# mean "correct". M5 bars come from a DIFFERENT MT5 subsystem entirely
# (bar aggregation, not raw tick history) and carry a tick_volume field -
# an independent second opinion that doesn't share whatever corrupted the
# first one.

_CROSS_CHECK_MIN_RATIO = 0.65  # see cross_check_tick_density()'s docstring for the calibration


def cross_check_tick_density(symbol: str, date_from: datetime, date_to: datetime,
                              cache_dir: str = _DEFAULT_CACHE_DIR,
                              min_ratio: float = _CROSS_CHECK_MIN_RATIO) -> list[dict]:
    """Independent, MT5-native sanity check for the (symbol, date_from,
    date_to) cache entry. Comparing SUM(M5 tick_volume) against our own
    cached tick COUNT for the same calendar month gives a second opinion
    from a subsystem that doesn't share copy_ticks_range()'s failure
    mode. Empirically calibrated (2026-07-13, comparing known-good vs
    known-thinned real months): a genuinely healthy EURUSD month lands
    around 80-90% (M5's bar-aggregation tick_volume undercounts slightly
    relative to the raw tick stream - a real, expected gap, not noise), a
    thinned one around 50%. Cross-checked against XAUUSD too (not just
    EURUSD) on two confirmed-healthy months: ~91% both times - a
    DIFFERENT symbol with a very different volatility/liquidity profile
    landed in the same "healthy" neighborhood, not a coincidence specific
    to EURUSD's own tick characteristics. min_ratio=0.65 sits with
    comfortable margin below every healthy reading seen so far (both
    symbols) and above the one confirmed-thinned reading - still worth
    re-verifying on a couple of real months before trusting it fully for
    a symbol neither of these two.

    Requires an existing mt5_feed.connect() (fetches M5 bars fresh - the
    whole point is comparing against something our OWN tick cache did not
    itself produce). Note: copy_rates_range() has its own unrelated
    failure mode for very old ranges if the terminal's `maxbars` setting
    is too low (see mt5_feed._check_maxbars()) - a month with
    m5_tick_volume=0 despite ticks being present usually means THAT, not
    a real absence of bar data, and is deliberately reported as
    not-suspect (nothing to compare against) rather than a false
    positive.

    Returns one dict per calendar month touched by [date_from, date_to):
    {"month", "tick_count", "m5_tick_volume", "ratio", "suspect"}."""
    from . import mt5_feed
    date_to = _clamp_future(date_to)
    path = _cache_path(symbol, date_from, date_to, cache_dir)
    if not os.path.exists(path):
        raise CacheMiss(f"no cached ticks for {symbol} {date_from}..{date_to} in {cache_dir} - "
                         f"nothing to cross-check")
    ticks = pd.read_parquet(path, columns=["time"])

    bars = mt5_feed.fetch_rates_range(symbol, "M5", date_from, date_to)
    bars["time"] = pd.to_datetime(bars["time"], unit="s")

    tick_monthly = ticks.set_index("time").assign(x=1)["x"].resample("MS").count()
    bar_monthly = bars.set_index("time")["tick_volume"].resample("MS").sum()

    out = []
    for month in sorted(set(tick_monthly.index) | set(bar_monthly.index)):
        tc = int(tick_monthly.get(month, 0))
        mv = int(bar_monthly.get(month, 0))
        ratio = (tc / mv) if mv > 0 else None
        out.append({
            "month": month.strftime("%Y-%m"),
            "tick_count": tc,
            "m5_tick_volume": mv,
            "ratio": round(ratio, 3) if ratio is not None else None,
            "suspect": ratio is not None and ratio < min_ratio,
        })
    return out


class _ArrayColumn:
    """Duck-types the two accessors every engine/consumer uses on a ticks
    DataFrame column: .values and .to_numpy()."""

    __slots__ = ("_arr",)

    def __init__(self, arr):
        self._arr = arr

    @property
    def values(self):
        return self._arr

    def to_numpy(self):
        return self._arr


class TickArrays:
    """Zero-copy stand-in for the ticks DataFrame (speed step 3): the
    engines and workers only ever do ticks["time"].values /
    ticks["bid"].to_numpy() / ticks["ask"].to_numpy() / len(ticks), so a
    thin shim over three numpy arrays (memory-mapped .npy sidecars in the
    mmap path) serves them without pandas ever consolidating a copy. With
    mmap-backed arrays the OS page cache shares ONE physical copy of the
    tick window across every worker process on the box - the per-worker
    private footprint drops by the whole tick block, and "loading" is a
    few mmap calls instead of a parquet parse."""

    __slots__ = ("_cols",)

    def __init__(self, times, bids, asks):
        self._cols = {"time": times, "bid": bids, "ask": asks}

    def __getitem__(self, name) -> _ArrayColumn:
        return _ArrayColumn(self._cols[name])

    def __len__(self) -> int:
        return len(self._cols["time"])


_SIDECARS = ((".times.npy", "time"), (".bid.npy", "bid"), (".ask.npy", "ask"))


def assemble_window(symbol: str, date_from: datetime, date_to: datetime,
                     cache_dir: str = _DEFAULT_CACHE_DIR) -> pd.DataFrame:
    """Builds the exact [date_from, date_to) entry by SPLICING every cached
    entry overlapping the range and broker-fetching ONLY the uncovered
    subranges (Tick Manager «склейка», 2026-07-19). Against a wedge-prone
    History-Center downloader this halves broker traffic vs a blind
    full-window load_or_fetch when part of the range is already cached
    (the USDCAD/USDJPY year assembly: 2025 halves were cached, only the
    2024 halves needed fetching). Writes the merged entry + sidecars +
    quality like a fresh fetch and returns the DataFrame."""
    path = _cache_path(symbol, date_from, date_to, cache_dir)
    if os.path.exists(path):
        return pd.read_parquet(path)

    import re as _re
    bdir = broker_cache_dir(cache_dir)
    pat = _re.compile(rf"^{_re.escape(symbol)}_(\d{{4}}-\d\d-\d\d)_(\d{{4}}-\d\d-\d\d)_[0-9a-f]+\.parquet$")
    entries = []
    for name in os.listdir(bdir) if os.path.isdir(bdir) else []:
        m = pat.match(name)
        if not m:
            continue
        a, b = datetime.fromisoformat(m.group(1)), datetime.fromisoformat(m.group(2))
        if b <= date_from or a >= date_to:
            continue
        entries.append((a, b, os.path.join(bdir, name)))
    entries.sort()

    from . import mt5_feed
    pieces: list[pd.DataFrame] = []
    cursor = date_from
    for a, b, epath in entries:
        if b <= cursor:
            continue
        if a > cursor:
            print(f"[tick_cache] assemble {symbol}: fetching uncovered "
                  f"{cursor:%Y-%m-%d}..{min(a, date_to):%Y-%m-%d}", flush=True)
            fetched = mt5_feed.fetch_ticks_range(symbol, cursor, min(a, date_to))
            # fetch_ticks_range includes BOTH boundaries; the next entry
            # slice starts at `a` - keep this piece half-open so pieces
            # stay disjoint without any dedupe
            pieces.append(fetched[fetched["time"] < min(a, date_to)])
        df = pd.read_parquet(epath)
        lo, hi = max(cursor, a), min(b, date_to)
        pieces.append(df[(df["time"] >= lo) & (df["time"] < hi)])
        cursor = hi
        if cursor >= date_to:
            break
    if cursor < date_to:
        print(f"[tick_cache] assemble {symbol}: fetching uncovered tail "
              f"{cursor:%Y-%m-%d}..{date_to:%Y-%m-%d}", flush=True)
        pieces.append(mt5_feed.fetch_ticks_range(symbol, cursor, date_to))

    # pieces are disjoint half-open segments by construction - no dedupe:
    # exact-time drop_duplicates thins same-second rows (splice_into_gap note)
    merged = (pd.concat(pieces, ignore_index=True)
              .sort_values("time", kind="stable")
              .reset_index(drop=True))
    _write_entry_atomic(path, merged, symbol, date_from, date_to)
    _warn_gaps(symbol, load_quality(symbol, date_from, date_to, cache_dir).get("gaps", []))
    return merged


def materialize_window(symbol: str, date_from: datetime, date_to: datetime,
                        cache_dir: str = _DEFAULT_CACHE_DIR) -> str:
    """Writes an EXACT cache entry (parquet + mmap sidecars + quality) for
    [date_from, date_to), sliced from an already-cached COVERING window -
    never fetches from the broker (raises CacheMiss if nothing covers).

    Built for shipping a narrow window to a remote worker (2026-07-19
    multi-symbol year campaign): rsync'ing a one-year slice (~hundreds of
    MB) instead of the multi-GB multi-year covering file is the
    cache-locality half of the "не толчея данных" requirement. No-op
    (returns the existing path) when the exact entry already exists."""
    path = _cache_path(symbol, date_from, date_to, cache_dir)
    if os.path.exists(path):
        return path
    df = load_or_fetch(symbol, date_from, date_to, cache_dir, require_cache=True)
    _write_entry_atomic(path, df, symbol, date_from, date_to)
    return path


def _write_entry_atomic(path: str, df: pd.DataFrame, symbol: str,
                        date_from: datetime, date_to: datetime) -> None:
    """Writes parquet + mmap sidecars + quality atomically, cleaning EVERY
    .tmp on ANY failure (2026-07-19: a mid-write ENOSPC during the year
    campaign left 15GB of orphaned .tmp across the day's crashes - a
    disk-full write must not itself leak the disk)."""
    def _replace_with_retry(src: str, dst: str) -> None:
        # WinError-5 retry ladder (2026-07-28, EURCAD/USDCAD repair legs): on
        # Windows os.replace fails with PermissionError while ANY reader (a
        # gui-server status scan, a worker's mmap/_parquet_ok probe) holds the
        # destination open without FILE_SHARE_DELETE - same class _save_state
        # ladders around. Applies to the parquet AND every sidecar (the first
        # ladder covered only the parquet; times.npy then failed the same way
        # and left a stale-sidecar mismatch that had to be cleaned by hand).
        for _attempt in range(6):
            try:
                os.replace(src, dst)
                return
            except PermissionError:
                if _attempt == 5:
                    raise
                time.sleep(0.2 * (_attempt + 1))

    tmps: list[str] = []
    try:
        tmp = f"{path}.{os.getpid()}.tmp"
        tmps.append(tmp)
        df.to_parquet(tmp, index=False)
        _replace_with_retry(tmp, path)
        tmps.pop()
        for suffix, col in _SIDECARS:
            arr = df[col].values if col == "time" else df[col].to_numpy()
            sp = path + suffix
            tmp = f"{sp}.{os.getpid()}.tmp"
            tmps.append(tmp)
            with open(tmp, "wb") as f:
                np.save(f, np.ascontiguousarray(arr))
            _replace_with_retry(tmp, sp)
            tmps.pop()
        quality = _quality_from_gaps(
            symbol, detect_gaps(df["time"].values, date_from=date_from, date_to=date_to),
            date_from, date_to)
        _write_quality(path, quality)
    except BaseException:
        for tmp in tmps:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def _mmap_sidecars_or_purge(sidecar_paths: list[str]):
    """np.load(mmap) the three sidecars, VALIDATING readability. An
    unreadable sidecar - a legacy object-dtype .npy from the pre-ms era
    (np.load refuses: "pickled data"), or a torn write - used to hard-fail
    every worker that touched the window forever, because self-heal only
    triggered on a MISSING file (2026-07-28 audit smoke: FARMNODE held a
    2025-era EURUSD times.npy exactly like that). Now: delete all three so
    the caller's rebuild path regenerates them from the parquet, and return
    None ("treat as missing")."""
    arrs = []
    for p in sidecar_paths:
        try:
            arrs.append(np.load(p, mmap_mode="r"))
        except (ValueError, OSError, EOFError):
            print(f"[tick_cache] sidecar {os.path.basename(p)} unreadable - purging all "
                  f"three for a rebuild from the parquet", flush=True)
            del arrs  # release any mmap handles before deleting (Windows)
            for q in sidecar_paths:
                try:
                    os.remove(q)
                except OSError:
                    pass
            return None
    return tuple(arrs)


def _covering_window_view(symbol: str, date_from: datetime, date_to: datetime,
                          cache_dir: str):
    """Sub-window as a SLICE OF THE COVERING WINDOW'S mmap sidecars - no pandas,
    no private copy, one physical tape per machine shared through the page cache.

    T-281. The road was named 09.09 in T-262 ("отдавать подокно ВИДОМ на сайдкары
    покрывающего окна") and stayed open because a cheaper valve stopped the fire:
    --no-slice-cache killed the disk cost of materializing 470 slices per hour, and
    the memory cost it traded for was written down as an honest swap, not a win.
    Measured 12.09 on the live 24-month campaign: worker private memory 7 251 MB
    average, 8 862 worst, against 8.8 MB of file-backed pages - the tape was private
    in every worker because no exact-window sidecar existed and the loader fell
    through to a pandas frame of the WHOLE covering window (up to 132M rows), then
    masked it into a second copy.

    Why a slice is safe where a mask is not: numpy slicing of a memmap returns a
    VIEW - the pages stay file-backed and shared - while boolean masking allocates.
    searchsorted(left/right) on the sorted times reproduces the old mask's inclusive
    [date_from, date_to] bounds exactly, so the arrays handed to the engine are the
    same values in the same order; the card is expected bit-identical, and that is
    checked over the whole corpus by scripts/t281_card_parity.py.

    Returns None whenever anything is not exactly right (no covering window, no
    sidecars, unreadable sidecars, empty range) - the caller then takes the old path.
    """
    covering = _find_covering_window(symbol, date_from, date_to, cache_dir,
                                     prefer_widest=True)
    if covering is None:
        return None
    sides = [covering + suffix for suffix, _ in _SIDECARS]
    if not all(os.path.exists(q) for q in sides):
        return None
    loaded = _mmap_sidecars_or_purge(sides)
    if loaded is None:
        return None
    t, b, a = loaded
    lo = pd.Timestamp(date_from).to_datetime64()
    hi = pd.Timestamp(date_to).to_datetime64()
    i0 = int(np.searchsorted(t, lo, side="left"))
    i1 = int(np.searchsorted(t, hi, side="right"))
    if i1 <= i0:
        return None
    return TickArrays(t[i0:i1], b[i0:i1], a[i0:i1])


def load_or_fetch_mmap(symbol: str, date_from: datetime, date_to: datetime,
                        cache_dir: str = _DEFAULT_CACHE_DIR, require_cache: bool = False) -> TickArrays:
    """load_or_fetch(), but returning memory-mapped TickArrays: alongside
    the parquet cache entry it maintains three .npy sidecars (datetime64[ns]
    times + float64 bid/ask) written atomically (tmp + os.replace, so
    concurrent workers can't see a half-written file), and serves them via
    np.load(mmap_mode="r"). If the parquet entry doesn't exist on disk
    (e.g. tests monkeypatching load_or_fetch with a synthetic frame), the
    frame's own arrays are wrapped instead - same duck type, no files
    written."""
    if os.environ.get("NEVOD_TICK_INMEM"):
        # T-421 (T-674's in-memory loader): on a full disk the 24-bytes-a-tick mmap sidecars are
        # what kills the run. Build the arrays in memory from load_or_fetch instead - no .npy written.
        df = load_or_fetch(symbol, date_from, date_to, cache_dir=cache_dir, require_cache=require_cache)
        return TickArrays(df["time"].values, df["bid"].to_numpy(), df["ask"].to_numpy())
    path = _cache_path(symbol, date_from, date_to, cache_dir)
    sidecar_paths = [path + suffix for suffix, _ in _SIDECARS]

    if all(os.path.exists(p) for p in sidecar_paths):
        loaded = _mmap_sidecars_or_purge(sidecar_paths)
        if loaded is not None:
            t, b, a = loaded
            if not os.path.exists(_quality_path(path)):
                quality = _quality_from_gaps(
                    symbol, detect_gaps(t, date_from=date_from, date_to=date_to),
                    date_from, date_to)
                _write_quality(path, quality)
                _warn_gaps(symbol, quality["gaps"])
            return TickArrays(t, b, a)
        # unreadable sidecars were purged - fall through to the guarded
        # rebuild below exactly as if they had been missing all along

    # T-281: ПОДОКНО ВИДОМ, А НЕ КОПИЕЙ. Клапан --no-slice-cache (08.09) убрал
    # дисковую цену среза, но взамен лента стала приватной у каждого воркера: точного
    # файла окна нет, и загрузчик уходил в pandas-фрейм ПОКРЫВАЮЩЕГО окна с последующей
    # маской - две полные копии подряд. Замер 12.09 на живой кампании: приватных 7 251 МБ
    # в среднем при 8.8 МБ файловых. Здесь сначала пробуем отдать срез сайдкаров
    # покрывающего окна: срез memmap остаётся файловым и общим на машину.
    # Блеск-радиус намеренно узкий - только режим кампаний. Расширять на общий случай
    # можно будет после того, как замер и сверка корпуса подтвердят обе половины:
    # Pss_File вырос, Pss_Anon упал, карточка бит в бит.
    # РАСШИРЕНО НА ОБЩИЙ СЛУЧАЙ 13.09.2026 (решение оператора). Сперва вид, потом всё
    # остальное - и это правильный порядок по трём причинам. Память: срез memmap
    # файловый и общий на машину, ровно как материализованное точное окно, только
    # бесплатно. Диск: материализация стоит около 334 МБ на окно, и на тысяче окон она
    # убивает том - за час /data уходил в 100%, а том, доведённый до нуля, этот проект
    # уже терял (T-250). Время: не надо ни разбирать parquet, ни строить сайдкары.
    # ЦЕНА, КОТОРУЮ ЗДЕСЬ ПЛАТИМ, названа честно: точного файла окна не появляется, и
    # провенанс называет ПОКРЫВАЮЩЕЕ окно, а не судимое - слабее, но не молчит (та же
    # плата, что у клапана --no-slice-cache с 08.09). Кому нужна именно материализация -
    # NEVOD_FORCE_SLICE_CACHE=1 возвращает прежний путь целиком.
    if os.environ.get("NEVOD_FORCE_SLICE_CACHE") != "1":
        view = _covering_window_view(symbol, date_from, date_to, cache_dir)
        if view is not None:
            return view

    # SIDECAR-BUILD STAMPEDE GUARD (2026-07-27, the FARMNODE swap-storm): when a
    # fresh multi-GB parquet lands on a box (preflight auto-ship) and N
    # workers start at once, EVERY one of them used to reach load_or_fetch
    # below, decompress the full frame into RAM (~3-4GB for a 4-year window)
    # and rebuild the SAME sidecars - 28 concurrent first-touches put the
    # FARMNODE into an OOM/swap storm that killed sshd and every service on it.
    # Same fetch-lock convention as the broker-fetch path: ONE process pays
    # the load+build, the rest poll cheaply and mmap the finished arrays.
    got_lock = False
    lock_path = path + ".sidecars.lock"
    if os.path.exists(path):
        got_lock = _try_acquire_fetch_lock(lock_path)
        if not got_lock:
            if _wait_for_fetch_lock(lock_path, sidecar_paths[-1]) \
                    and all(os.path.exists(p) for p in sidecar_paths):
                loaded = _mmap_sidecars_or_purge(sidecar_paths)
                if loaded is not None:
                    t, b, a = loaded
                    if not os.path.exists(_quality_path(path)):
                        quality = _quality_from_gaps(
                            symbol, detect_gaps(t, date_from=date_from, date_to=date_to),
                            date_from, date_to)
                        _write_quality(path, quality)
                        _warn_gaps(symbol, quality["gaps"])
                    return TickArrays(t, b, a)
            # holder crashed without producing the sidecars - take over
            got_lock = _try_acquire_fetch_lock(lock_path)
    try:
        df = load_or_fetch(symbol, date_from, date_to, cache_dir=cache_dir, require_cache=require_cache)

        if not os.path.exists(path):
            return TickArrays(df["time"].values, df["bid"].to_numpy(), df["ask"].to_numpy())

        def _build_missing_sidecars() -> None:
            for (suffix, col), sp in zip(_SIDECARS, sidecar_paths):
                if os.path.exists(sp):
                    continue
                arr = df[col].values if col == "time" else df[col].to_numpy()
                tmp = f"{sp}.{os.getpid()}.tmp"
                with open(tmp, "wb") as f:
                    np.save(f, np.ascontiguousarray(arr))
                # WinError-5 tolerance (2026-07-28 audit, seen live twice in
                # one evening on WF OOS legs): on Windows os.replace fails
                # with PermissionError while ANOTHER racing builder holds/
                # publishes the same destination. Retry briefly; if the
                # destination exists after the retries, the OTHER builder won
                # with identical content (same parquet -> same bytes) - use
                # its file instead of crashing the whole trial.
                for _attempt in range(6):
                    try:
                        os.replace(tmp, sp)
                        break
                    except PermissionError:
                        if _attempt == 5:
                            try:
                                os.remove(tmp)
                            except OSError:
                                pass
                            if not os.path.exists(sp):
                                raise
                        else:
                            time.sleep(0.2 * (_attempt + 1))

        _build_missing_sidecars()
        loaded = _mmap_sidecars_or_purge(sidecar_paths)
        if loaded is None:
            # a PRE-EXISTING sidecar (skipped above) was unreadable and got
            # purged - rebuild the now-missing ones from the frame we hold
            _build_missing_sidecars()
            loaded = _mmap_sidecars_or_purge(sidecar_paths)
            if loaded is None:
                raise RuntimeError(f"sidecars for {os.path.basename(path)} unreadable even "
                                   f"after a rebuild from the parquet - disk/filesystem problem?")
        t, b, a = loaded
        return TickArrays(t, b, a)
    finally:
        if got_lock:
            try:
                os.remove(lock_path)
            except OSError:
                pass


def build_sidecars(path: str, force: bool = False) -> list[str]:
    """Build the three .npy mmap sidecars for an ALREADY CACHED parquet.

    Same arrays, same atomic publish and the same stampede lock as
    load_or_fetch_mmap's internal builder - but addressed by PATH instead
    of by (symbol, window). A box that holds the parquet can therefore
    repair its own sidecars without knowing which window the file is, and
    without a broker connection: nothing here touches MT5, so it runs on
    the farm exactly as it runs here.

    T-219 (2026-09-05): the farm's disk janitor (scripts/cache_gc.py, fired
    by fleet_heal.py on the DISK_LOW trigger) evicts sidecars by age while
    the parquet stays - 21 + 27 of them, 15.8 GiB, in two sweeps on 05.09.
    The next morning's preflight answered that by shipping the whole ~1 GB
    slice back over the LAN, 15 symbols of it. Rebuilding from the parquet
    that is ALREADY on the box costs a minute of farm CPU and zero network,
    which is why the preflight now calls this over ssh instead of scp'ing.

    Rebuilds a sidecar that is present but EMPTY as well as one that is
    absent - the ABSENT-only self-heal is precisely what let a 0-byte
    .times.npy survive (see the sidecar-integrity note in
    optimize_supervisor_config_fast._remote_preflight). force=True rewrites
    even healthy ones.

    Returns the sidecar paths that were (re)written; [] if there was
    nothing to do.
    """
    if not os.path.exists(path):
        raise CacheMiss(f"no parquet at {path} - nothing to build sidecars from")
    # NEVER build from a torn parquet: the sidecars would look healthy
    # (non-empty, readable) while describing a truncated window, and the
    # mmap path trusts them over the parquet. Loud refusal instead.
    if not _parquet_ok(path):
        raise ValueError(f"{os.path.basename(path)} is torn/unreadable as a parquet - "
                          f"refusing to build sidecars from it")

    def _todo() -> list[tuple[str, str, bool]]:
        out = []
        for suffix, col in _SIDECARS:
            sp = path + suffix
            existed = os.path.exists(sp)
            size = os.path.getsize(sp) if existed else 0
            if force or not existed or size <= 0:
                out.append((sp, col, existed))
        return out

    todo = _todo()
    if not todo:
        return []

    # Same guard as load_or_fetch_mmap: ONE process pays the multi-GB
    # decompress, the rest wait. Without it a preflight-triggered build and
    # a first worker's build can land on the same window at the same time -
    # which is the 2026-07-27 swap storm in miniature.
    lock_path = path + ".sidecars.lock"
    got_lock = _try_acquire_fetch_lock(lock_path)
    if not got_lock:
        _wait_for_fetch_lock(lock_path, todo[-1][0])
        todo = _todo()
        if not todo:
            return []
        got_lock = _try_acquire_fetch_lock(lock_path)
    try:
        df = pd.read_parquet(path)
        written = []
        for sp, col, existed in todo:
            arr = df[col].values if col == "time" else df[col].to_numpy()
            tmp = f"{sp}.{os.getpid()}.tmp"
            with open(tmp, "wb") as f:
                np.save(f, np.ascontiguousarray(arr))
            # accept_winner only where the destination was ABSENT: there a
            # racing builder's file is our file (same parquet -> same
            # bytes). Where it EXISTED, it existed because it was empty or
            # because force was asked for - keeping someone else's copy
            # would leave exactly the file we came to replace.
            _replace_or_accept_winner(tmp, sp, accept_winner=not existed)
            written.append(sp)
        return written
    finally:
        if got_lock:
            try:
                os.remove(lock_path)
            except OSError:
                pass


def _cli(argv: list[str] | None = None) -> int:
    """`python -m python_bridge.tick_cache --build-sidecars <parquet>...`

    The remote half of T-219: the preflight runs this over ssh on the farm
    when a window's parquet is intact but its mmap sidecars are gone, so a
    gigabyte does not cross the LAN to replace a file the box can rebuild
    from what it already has.
    """
    import argparse
    ap = argparse.ArgumentParser(
        prog="python -m python_bridge.tick_cache",
        description="Cache maintenance that needs no broker connection.")
    ap.add_argument("--build-sidecars", nargs="+", required=True, metavar="PARQUET",
                    help="rebuild the .times/.bid/.ask .npy mmap sidecars of these "
                         "cached parquet windows (missing or 0-byte ones only)")
    ap.add_argument("--force", action="store_true",
                    help="rewrite sidecars even when they look healthy")
    ns = ap.parse_args(argv)
    rc = 0
    for p in ns.build_sidecars:
        t0 = time.time()
        try:
            written = build_sidecars(p, force=ns.force)
        except Exception as e:  # noqa: BLE001 - one bad window must not hide the rest
            print(f"[tick_cache] FAILED {os.path.basename(p)}: {type(e).__name__}: {e}",
                  flush=True)
            rc = 1
            continue
        if written:
            print(f"[tick_cache] {os.path.basename(p)}: built {len(written)} sidecar(s) "
                  f"in {time.time() - t0:.1f}s", flush=True)
        else:
            print(f"[tick_cache] {os.path.basename(p)}: sidecars already complete", flush=True)
    return rc


def _rate_cache_path(symbol: str, timeframe: str, date_from: datetime, date_to: datetime, cache_dir: str) -> str:
    key = f"{symbol}_{timeframe}_{date_from.isoformat()}_{date_to.isoformat()}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return os.path.join(cache_dir, f"{symbol}_{timeframe}_{date_from.date()}_{date_to.date()}_{digest}_rates.parquet")


def load_or_fetch_rates(symbol: str, timeframe: str, date_from: datetime, date_to: datetime,
                         cache_dir: str = _DEFAULT_CACHE_DIR, require_cache: bool = False) -> pd.DataFrame:
    """Same fetch-once/serve-from-disk pattern as load_or_fetch, for OHLC
    bars (mt5_feed.fetch_rates_range) instead of ticks - used by the
    supervisor schedule builder (regime/ADX computation needs bars, not
    ticks), so re-running the same regime search across many optuna trials
    doesn't re-fetch identical bar history from MT5 every time either.

    require_cache=True: see load_or_fetch's docstring - same reasoning.
    date_to clamped to the current hour: see load_or_fetch's docstring /
    _clamp_future's own docstring - same reason (a raw datetime.now()
    clamp would give every concurrent caller its own cache key)."""
    date_to = _clamp_future(date_to)
    os.makedirs(cache_dir, exist_ok=True)
    path = _rate_cache_path(symbol, timeframe, date_from, date_to, cache_dir)

    if os.path.exists(path) and _parquet_ok(path):
        return pd.read_parquet(path)

    # 2026-07-16 fix: same bug/fix as load_or_fetch's covering-window check
    # above - used to only run when require_cache=True, so the local
    # worker path (run_one_trial's actual path) went straight to a live
    # MT5 bars fetch on any exact-hash miss even when an already-cached
    # wider window fully covered the request. See load_or_fetch's comment
    # for the full incident writeup.
    covering_path = _find_covering_rate_window(symbol, timeframe, date_from, date_to, cache_dir)
    if covering_path is not None:
        wide_df = pd.read_parquet(covering_path)
        from_epoch, to_epoch = _epoch_utc(date_from), _epoch_utc(date_to)
        df = wide_df[(wide_df["time"] >= from_epoch) & (wide_df["time"] <= to_epoch)].reset_index(drop=True)
        # ТОТ ЖЕ КЛАПАН, ЧТО И У ТИКОВ (09.09.2026). Срез БАРОВ мал по отдельности, но
        # марафон дневных стартов наплодил их 8 293 штуки: по одному на окно и ещё по
        # одному на символ конверсии. Кэш баров ведёт себя как тиковый, и отключать
        # материализацию надо в обоих местах, иначе клапан лечит половину болезни.
        if os.environ.get(NO_SLICE_CACHE_ENV) == "1":
            return df
        df.to_parquet(path, index=False)
        return df

    if require_cache:
        raise CacheMiss(f"no cached {timeframe} bars for {symbol} {date_from}..{date_to} (or any "
                         f"wider covering window) in {cache_dir} - sync the cache from a machine "
                         f"with MT5 access first")

    lock_path = path + ".fetching"
    if not _try_acquire_fetch_lock(lock_path):
        if _wait_for_fetch_lock(lock_path, path):
            return pd.read_parquet(path)
        if not _try_acquire_fetch_lock(lock_path):
            if os.path.exists(path):
                return pd.read_parquet(path)
            raise RuntimeError(f"tick_cache: could not acquire fetch lock for {symbol} {timeframe} "
                                f"{date_from}..{date_to} after the previous holder went stale ({lock_path})")

    try:
        from . import mt5_feed
        df = mt5_feed.fetch_rates_range(symbol, timeframe, date_from, date_to)
        df.to_parquet(path, index=False)
        return df
    finally:
        try:
            os.remove(lock_path)
        except OSError:
            pass


def is_rates_cached(symbol: str, timeframe: str, date_from: datetime, date_to: datetime,
                     cache_dir: str = _DEFAULT_CACHE_DIR) -> bool:
    return os.path.exists(_rate_cache_path(symbol, timeframe, date_from, date_to, cache_dir))


def _pip_size_path(cache_dir: str) -> str:
    return os.path.join(cache_dir, "pip_sizes.json")


def save_pip_size(symbol: str, pip_size: float, cache_dir: str = _DEFAULT_CACHE_DIR) -> None:
    """Records a REAL mt5_feed.symbol_pip_size() reading so it can be
    synced alongside the tick/bar cache to a machine that can't call MT5
    at all (see load_pip_size) - accumulates across whichever symbols have
    actually been fetched for real at least once.

    Concurrent-safe: parallel workers all call this on startup, and a plain
    read-modify-write let one worker read the file mid-truncation of
    another's open(path, "w") - a JSONDecodeError on an empty file killed a
    basket worker on 2026-07-08. The read tolerates a torn/empty file (the
    data is a tiny idempotent cache, every writer re-derives it from a real
    MT5 reading) and the write goes through a temp file + os.replace, which
    is atomic on both NTFS and POSIX, so readers only ever see a complete
    document."""
    os.makedirs(cache_dir, exist_ok=True)
    path = _pip_size_path(cache_dir)
    data = {}
    if os.path.exists(path):
        try:
            with open(path) as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as exc:
            # СОРВАННОЕ ЧТЕНИЕ - НЕ ПОВОД ПИСАТЬ (T-123, 21.08.2026).
            #
            # Здесь стояло `data = {}`, и это превращало сорванное ЧТЕНИЕ в
            # УДАЛЕНИЕ: воркер честно и атомарно записывал словарь из ОДНОГО
            # символа поверх накопленных. 21.08 файл, где жили девять
            # символов, стал {"AUDUSD": 0.0001}, и вместе с прочими пропал
            # pip size ЭТАЛОННОГО EURUSD - своего каталога спецификации у
            # него нет, значение жило только здесь. Ни один прогон не упал;
            # упала через час самопроверка чужого прибора.
            #
            # Пропустить запись ДЕШЕВЛЕ, чем стереть: кэш идемпотентен,
            # следующий воркер запишет своё значение заново (они зовут это
            # на старте все), а стёртые чужие символы не вернёт никто.
            # Именно ради гонки эта ветка и заводилась 08.07 - гонка
            # по-прежнему не роняет воркера, просто больше не стоит чужих
            # данных.
            #
            # И НЕ МОЛЧА: навсегда испорченный файл иначе перестал бы
            # обновляться, и никто бы не узнал - вторая беда того же класса.
            print(f"[pip_sizes] {path}: чтение не удалось "
                  f"({type(exc).__name__}), запись {symbol} ПРОПУЩЕНА - "
                  f"иначе стёрлись бы остальные символы",
                  file=sys.stderr, flush=True)
            return
    data[symbol] = pip_size
    tmp_path = f"{path}.{os.getpid()}.tmp"
    with open(tmp_path, "w") as f:
        json.dump(data, f, indent=2)
    try:
        os.replace(tmp_path, path)
    except PermissionError:
        # Windows: replace fails while another worker holds the destination
        # open. The cache is idempotent - every writer derives the same
        # content from a real MT5 reading - so whoever won the race already
        # wrote what this worker wanted to write. (WinError 5 killed three
        # basket workers on 2026-07-08 when the naive read-modify-write was
        # first made "atomic" without this tolerance.)
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def load_pip_size(symbol: str, cache_dir: str = _DEFAULT_CACHE_DIR) -> float:
    """Raises CacheMiss if this symbol was never recorded via save_pip_size
    on a machine with real MT5 access - a remote worker must never guess.
    A cached SymbolSpec (tick_cache/<symbol>/spec.json, task #19) counts as
    a recording: its pip_size comes from the same broker symbol_info."""
    path = _pip_size_path(cache_dir)
    data = {}
    if os.path.exists(path):
        with open(path) as f:
            data = json.load(f)
    if symbol in data:
        return data[symbol]
    spec_path = os.path.join(cache_dir, symbol, "spec.json")
    if os.path.exists(spec_path):
        from .symbol_spec import SymbolSpec
        with open(spec_path, encoding="utf-8") as f:
            return SymbolSpec(**json.load(f)).pip_size
    raise CacheMiss(f"{symbol} not in {path} and no {spec_path} - run "
                    f"`python scripts/symbols.py fetch-spec {symbol}` on the MT5 box first")


if __name__ == "__main__":
    sys.exit(_cli())
