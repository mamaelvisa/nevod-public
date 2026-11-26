import json
import os
import threading
import time
from datetime import datetime, timedelta
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from python_bridge import tick_cache
from python_bridge.tick_cache import _quality_from_gaps, _trading_seconds, detect_gaps


def _msify(times):
    """Разложить метки по миллисекундам внутри секунды.

    Кэш стандартизован на настоящие ms-тики (time_msc, 2026-07-26), и
    entry_resolution() судит запись по доле меток с ненулевой долей
    секунды: если больше половины ровные, запись объявляется наследием
    ('s') и assert_data_verified её ОТКАЗЫВАЕТ.

    Синтетика из pd.date_range даёт ровные секунды по построению, поэтому
    восемь тестов легли на этой проверке ещё до правок 08.08 (проверено
    откатом). Лечить это выключателем NEVOD_ALLOW_S_TICKS значило бы
    навсегда увести тесты с того пути, который они обязаны проверять:
    данные в тестах должны соответствовать стандарту, а не обходить его.
    """
    idx = pd.DatetimeIndex(times)
    return idx + pd.to_timedelta((np.arange(len(idx)) % 900) + 1, unit="ms")


def _fake_ticks():
    return pd.DataFrame({
        "time": _msify(pd.date_range("2025-01-01", periods=5, freq="1s")),
        "bid": [1.1] * 5,
        "ask": [1.1002] * 5,
    })


def _fake_ticks_covering(date_from, date_to, freq="30min"):
    """Лента, которая ДОХОДИТ до обеих границ своего окна.

    Пяти секундных тиков из _fake_ticks() довольно там, где тесту нужно
    просто «какие-то данные на диске». Но с 07.09.2026 (T-241 п.3) лента,
    не достающая до границ запроса, - это дыра в отчёте о качестве, и
    тест про ЧИСТОЕ окно обязан отдавать ленту, которая окно закрывает.
    Шаг 30 минут: он ниже часового порога detect_gaps, поэтому внутренних
    дыр такая лента не создаёт нигде, включая выходные."""
    times = pd.date_range(date_from, date_to, freq=freq)
    return pd.DataFrame({"time": _msify(times),
                         "bid": [1.1] * len(times), "ask": [1.1002] * len(times)})


def test_cache_miss_fetches_and_writes_then_hit_reads_from_disk(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2)

    assert not tick_cache.is_cached(symbol, date_from, date_to, cache_dir)

    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()) as mock_fetch:
        df1 = tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)
        assert mock_fetch.call_count == 1

    assert tick_cache.is_cached(symbol, date_from, date_to, cache_dir)

    with patch("python_bridge.mt5_feed.fetch_ticks_range") as mock_fetch_2:
        df2 = tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)
        mock_fetch_2.assert_not_called()

    pd.testing.assert_frame_equal(df1.reset_index(drop=True), df2.reset_index(drop=True))


# --- require_cache=True "any wider covering window" fallback (STATE.md
# KNOWN ISSUE, 2026-07-14/15): a remote worker has no mt5_feed fallback at
# all, so an EXACT-filename cache miss used to be fatal (CacheMiss) even
# when a wider already-cached window trivially covered the same range -
# real 2026-07-14 symptom was 9 fresh reference-catalog campaigns failing
# their FARMNODE half this way. Fixed via _find_covering_window/
# _find_covering_rate_window + materializing the exact-window slice.

def test_require_cache_raises_when_nothing_covers_the_window(tmp_path):
    cache_dir = str(tmp_path)
    with pytest.raises(tick_cache.CacheMiss):
        tick_cache.load_or_fetch("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2),
                                  cache_dir, require_cache=True)


def test_require_cache_serves_slice_from_a_wider_covering_window(tmp_path):
    cache_dir = str(tmp_path)
    symbol = "EURUSD"
    wide_from, wide_to = datetime(2025, 1, 1), datetime(2025, 3, 1)
    narrow_from, narrow_to = datetime(2025, 1, 10), datetime(2025, 1, 20)

    wide_ticks = pd.DataFrame({
        "time": pd.date_range("2025-01-01", "2025-02-01", periods=50),
        "bid": [1.1] * 50,
        "ask": [1.1002] * 50,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=wide_ticks):
        tick_cache.load_or_fetch(symbol, wide_from, wide_to, cache_dir)

    # exact-window path is genuinely absent - only the wider one exists
    assert not tick_cache.is_cached(symbol, narrow_from, narrow_to, cache_dir)

    df = tick_cache.load_or_fetch(symbol, narrow_from, narrow_to, cache_dir, require_cache=True)
    assert not df.empty
    assert df["time"].min() >= narrow_from
    assert df["time"].max() <= narrow_to

    # materialized under the exact hash too - next call hits the fast path,
    # no directory scan needed, and is_cached() now reports it present
    assert tick_cache.is_cached(symbol, narrow_from, narrow_to, cache_dir)


def test_require_cache_picks_the_smallest_covering_window(tmp_path):
    cache_dir = str(tmp_path)
    symbol = "EURUSD"
    narrow_from, narrow_to = datetime(2025, 1, 10), datetime(2025, 1, 20)

    small_ticks = pd.DataFrame({
        "time": pd.date_range("2025-01-05", "2025-01-25", periods=10),
        "bid": [1.1] * 10, "ask": [1.1002] * 10,
    })
    huge_ticks = pd.DataFrame({
        "time": pd.date_range("2024-01-01", "2026-01-01", periods=10),
        "bid": [1.2] * 10, "ask": [1.2002] * 10,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=huge_ticks):
        tick_cache.load_or_fetch(symbol, datetime(2024, 1, 1), datetime(2026, 1, 1), cache_dir)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=small_ticks):
        tick_cache.load_or_fetch(symbol, datetime(2025, 1, 5), datetime(2025, 1, 25), cache_dir)

    covering = tick_cache._find_covering_window(symbol, narrow_from, narrow_to, cache_dir)
    assert covering is not None and "2025-01-05" in covering  # the tighter window, not the huge one


def test_require_cache_rates_serves_slice_from_a_wider_covering_window(tmp_path):
    cache_dir = str(tmp_path)
    symbol, timeframe = "EURUSD", "H1"
    wide_from, wide_to = datetime(2025, 1, 1), datetime(2025, 3, 1)
    narrow_from, narrow_to = datetime(2025, 1, 10), datetime(2025, 1, 20)

    epoch = lambda dt: tick_cache._epoch_utc(dt)  # noqa: E731
    wide_bars = pd.DataFrame({
        "time": [epoch(datetime(2025, 1, 1)) + i * 3600 for i in range(0, 24 * 59, 6)],
        "open": 1.1, "high": 1.11, "low": 1.09, "close": 1.1, "spread": 5,
    })
    with patch("python_bridge.mt5_feed.fetch_rates_range", return_value=wide_bars):
        tick_cache.load_or_fetch_rates(symbol, timeframe, wide_from, wide_to, cache_dir)

    assert not tick_cache.is_rates_cached(symbol, timeframe, narrow_from, narrow_to, cache_dir)

    df = tick_cache.load_or_fetch_rates(symbol, timeframe, narrow_from, narrow_to,
                                         cache_dir, require_cache=True)
    assert not df.empty
    assert df["time"].min() >= epoch(narrow_from)
    assert df["time"].max() <= epoch(narrow_to)
    assert tick_cache.is_rates_cached(symbol, timeframe, narrow_from, narrow_to, cache_dir)


def test_require_cache_rates_raises_when_nothing_covers_the_window(tmp_path):
    cache_dir = str(tmp_path)
    with pytest.raises(tick_cache.CacheMiss):
        tick_cache.load_or_fetch_rates("EURUSD", "H1", datetime(2025, 1, 1), datetime(2025, 1, 2),
                                        cache_dir, require_cache=True)


# --- 2026-07-16 fix: the covering-window fallback above only ran when
# require_cache=True (the remote/Linux worker path) - the LOCAL worker
# path (require_cache=False, what run_one_trial/supervisor_worker.py
# always uses) went straight to a live MT5 fetch of the FULL requested
# range on any exact-hash miss, even when an already-cached wider window
# fully covered it (e.g. a grace-period tail pushing date_to one day past
# a manually-imported window's own end). Real incident: attempting a full
# ~4-year live re-fetch instead of slicing an already-cached ~4-year
# parquet - a 90-minute, 8.9GB-peak-memory single trial that then made
# the MT5 terminal look "broken" for every subsequent symbol. These tests
# lock in that a LOCAL (require_cache=False) caller also uses an existing
# covering window and never touches mt5_feed at all when one exists.

def test_local_worker_serves_slice_from_a_wider_covering_window_without_fetching(tmp_path):
    cache_dir = str(tmp_path)
    symbol = "EURUSD"
    wide_from, wide_to = datetime(2025, 1, 1), datetime(2025, 3, 1)
    narrow_from, narrow_to = datetime(2025, 1, 10), datetime(2025, 1, 20)

    wide_ticks = pd.DataFrame({
        "time": pd.date_range("2025-01-01", "2025-02-01", periods=50),
        "bid": [1.1] * 50,
        "ask": [1.1002] * 50,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=wide_ticks):
        tick_cache.load_or_fetch(symbol, wide_from, wide_to, cache_dir)

    assert not tick_cache.is_cached(symbol, narrow_from, narrow_to, cache_dir)

    # require_cache defaults to False here - the bug used to skip straight
    # to a live fetch attempt; fetch_ticks_range must NEVER be called
    with patch("python_bridge.mt5_feed.fetch_ticks_range") as mock_fetch:
        df = tick_cache.load_or_fetch(symbol, narrow_from, narrow_to, cache_dir)
        mock_fetch.assert_not_called()

    assert not df.empty
    assert df["time"].min() >= narrow_from
    assert df["time"].max() <= narrow_to
    assert tick_cache.is_cached(symbol, narrow_from, narrow_to, cache_dir)


def test_local_worker_rates_served_from_a_wider_covering_window_without_fetching(tmp_path):
    cache_dir = str(tmp_path)
    symbol, timeframe = "EURUSD", "H1"
    wide_from, wide_to = datetime(2025, 1, 1), datetime(2025, 3, 1)
    narrow_from, narrow_to = datetime(2025, 1, 10), datetime(2025, 1, 20)

    epoch = lambda dt: tick_cache._epoch_utc(dt)  # noqa: E731
    wide_bars = pd.DataFrame({
        "time": [epoch(datetime(2025, 1, 1)) + i * 3600 for i in range(0, 24 * 59, 6)],
        "open": 1.1, "high": 1.11, "low": 1.09, "close": 1.1, "spread": 5,
    })
    with patch("python_bridge.mt5_feed.fetch_rates_range", return_value=wide_bars):
        tick_cache.load_or_fetch_rates(symbol, timeframe, wide_from, wide_to, cache_dir)

    assert not tick_cache.is_rates_cached(symbol, timeframe, narrow_from, narrow_to, cache_dir)

    with patch("python_bridge.mt5_feed.fetch_rates_range") as mock_fetch:
        df = tick_cache.load_or_fetch_rates(symbol, timeframe, narrow_from, narrow_to, cache_dir)
        mock_fetch.assert_not_called()

    assert not df.empty
    assert tick_cache.is_rates_cached(symbol, timeframe, narrow_from, narrow_to, cache_dir)


def test_different_windows_get_different_cache_entries(tmp_path):
    cache_dir = str(tmp_path)
    symbol = "EURUSD"

    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()):
        tick_cache.load_or_fetch(symbol, datetime(2025, 1, 1), datetime(2025, 1, 2), cache_dir)

    assert not tick_cache.is_cached(symbol, datetime(2025, 2, 1), datetime(2025, 2, 2), cache_dir)
    assert tick_cache.is_cached(symbol, datetime(2025, 1, 1), datetime(2025, 1, 2), cache_dir)


# --- provenance checklist item 8 (2026-07-13, user request): "which exact
# tick bytes" a result was computed against, independent of code/worker
# identity (already covered by provenance.py's checksum/hmac block).

def test_window_checksum_none_when_never_fetched(tmp_path):
    assert tick_cache.window_checksum("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2), str(tmp_path)) is None


def test_window_checksum_is_stable_and_content_addressed(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)

    sha_a = tick_cache.window_checksum(symbol, date_from, date_to, cache_dir)
    sha_b = tick_cache.window_checksum(symbol, date_from, date_to, cache_dir)
    assert sha_a is not None
    assert sha_a == sha_b  # same bytes on disk -> same checksum, every time

    other_symbol, other_from, other_to = "XAUUSD", datetime(2025, 6, 3), datetime(2025, 6, 3, 12)
    other_ticks = pd.DataFrame({
        "time": pd.date_range("2025-06-03", periods=5, freq="1s"), "bid": [2000.0] * 5, "ask": [2000.5] * 5,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=other_ticks):
        tick_cache.load_or_fetch(other_symbol, other_from, other_to, cache_dir)
    sha_other = tick_cache.window_checksum(other_symbol, other_from, other_to, cache_dir)
    assert sha_other != sha_a  # different underlying bytes -> different checksum


def test_verify_window_checksum_matches_and_detects_mismatch(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)
    real_sha = tick_cache.window_checksum(symbol, date_from, date_to, cache_dir)

    assert tick_cache.verify_window_checksum(symbol, date_from, date_to, real_sha, cache_dir) is True
    assert tick_cache.verify_window_checksum(symbol, date_from, date_to, "not-the-real-hash", cache_dir) is False
    assert tick_cache.verify_window_checksum(symbol, date_from, date_to, None, cache_dir) is False


def test_window_checksum_writes_and_reuses_sidecar(tmp_path):
    """task #85 (2026-07-17): the sidecar exists after the first call and
    the SECOND call must not re-hash the file - proven by corrupting the
    on-disk parquet bytes after caching and confirming the (now-stale but
    still-valid-by-stamp) cached digest is returned unchanged, not a
    freshly (and differently) computed one."""
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)

    path = tick_cache._cache_path(symbol, date_from, date_to, cache_dir)
    sidecar = path + ".sha256"
    assert not os.path.exists(sidecar)

    first = tick_cache.window_checksum(symbol, date_from, date_to, cache_dir)
    assert os.path.exists(sidecar)

    # same mtime/size (overwrite in place, don't change the byte count) ->
    # the cached digest must come back verbatim even though the bytes on
    # disk no longer match it (proves the sidecar, not a fresh read,
    # answered the second call)
    st = os.stat(path)
    with open(path, "r+b") as f:
        f.write(b"\x00" * 16)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))

    second = tick_cache.window_checksum(symbol, date_from, date_to, cache_dir)
    assert second == first


def test_window_checksum_sidecar_invalidates_on_rewrite(tmp_path):
    """A genuinely re-fetched window (new mtime/size) must NOT get the
    stale cached digest back."""
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)
    first = tick_cache.window_checksum(symbol, date_from, date_to, cache_dir)

    path = tick_cache._cache_path(symbol, date_from, date_to, cache_dir)
    with open(path, "ab") as f:
        f.write(b"\x00" * 16)  # mtime/size genuinely change - no os.utime this time

    second = tick_cache.window_checksum(symbol, date_from, date_to, cache_dir)
    assert second != first


def test_verify_window_checksum_false_when_master_has_no_local_copy(tmp_path):
    """An absent cache entry on the verifying machine is not proof of
    anything - must not silently pass just because there's nothing to
    disagree with."""
    assert tick_cache.verify_window_checksum(
        "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2), "some-claimed-hash", str(tmp_path)) is False


# --- history-quality detector (2026-07-11, user request) -------------------
# detect_gaps must flag real holes in tick history while staying silent
# about the routine Friday-close/Sunday-open weekly market closure, and
# _quality_from_gaps must turn that into a bad_data_percent relative to
# TRADING time (weekends excluded from the denominator too).

def _times(*isoformats):
    return np.array([np.datetime64(s) for s in isoformats])


def test_no_gaps_on_dense_ticks():
    times = pd.date_range("2025-06-02", periods=1000, freq="1s").to_numpy()  # a Monday
    assert detect_gaps(times) == []


def test_ordinary_weekend_closure_not_flagged():
    # Friday 20:58 UTC -> Sunday 21:58 UTC: a normal ~49h weekly closure
    times = _times("2025-06-06T20:57:00", "2025-06-06T20:58:00",
                    "2025-06-08T21:58:00", "2025-06-08T21:59:00")
    assert detect_gaps(times) == []


def test_holiday_gap_starting_friday_is_flagged():
    # starts Friday but runs 4 days (e.g. a holiday weekend) - well past the
    # ordinary weekly closure window, must still be reported
    times = _times("2025-06-06T20:57:00", "2025-06-06T20:58:00",
                    "2025-06-10T21:58:00", "2025-06-10T21:59:00")
    gaps = detect_gaps(times)
    assert len(gaps) == 1
    assert gaps[0]["duration_hours"] > 58.0


def test_midweek_hole_is_flagged():
    times = _times("2025-06-03T10:00:00", "2025-06-03T10:01:00",
                    "2025-06-03T15:00:00", "2025-06-03T15:01:00")
    gaps = detect_gaps(times)
    assert len(gaps) == 1
    assert gaps[0]["start"].startswith("2025-06-03T10:01")
    assert gaps[0]["end"].startswith("2025-06-03T15:00")
    assert abs(gaps[0]["duration_hours"] - 4.983) < 0.01


def test_short_gap_below_threshold_ignored():
    times = _times("2025-06-03T10:00:00", "2025-06-03T10:30:00")
    assert detect_gaps(times, threshold_minutes=60.0) == []


def _daily_break_ticks(n_days: int, day0="2025-06-02"):
    """n_days of dense 10-min ticks from 01:00 to 23:54, leaving a ~66min
    gap every night between 23:54 and next day's 01:00 - mimics the
    XAUUSD daily settlement break found running --scan --force for real."""
    day0 = pd.Timestamp(day0)
    chunks = []
    for d in range(n_days):
        start = day0 + pd.Timedelta(days=d, hours=1)
        end = day0 + pd.Timedelta(days=d, hours=23, minutes=54)
        chunks.append(pd.date_range(start, end, freq="10min"))
    return np.sort(np.concatenate([c.values for c in chunks]))


def test_recurring_daily_break_is_not_flagged():
    # 4 days -> 3 identical overnight gaps, meeting the min-occurrence bar
    assert detect_gaps(_daily_break_ticks(4)) == []


def test_gap_recurring_only_twice_is_still_flagged():
    # 2 days -> only 1 overnight gap, below the min-occurrence bar
    gaps = detect_gaps(_daily_break_ticks(2))
    assert len(gaps) == 1


def test_irregular_gap_stays_flagged_alongside_routine_daily_pattern():
    times = list(_daily_break_ticks(4))
    # inject one extra, one-off 3h hole in the middle of day 1 (Tuesday)
    mid_day = pd.Timestamp("2025-06-02") + pd.Timedelta(days=1, hours=12)
    times = [t for t in times if not (mid_day <= pd.Timestamp(t) < mid_day + pd.Timedelta(hours=3))]
    gaps = detect_gaps(np.sort(np.array(times)))
    assert len(gaps) == 1
    assert gaps[0]["duration_hours"] > 2.5


def test_gap_on_a_known_holiday_is_tagged_not_dropped():
    # 2026-07-19 semantics change (the EURCHF 2025-01-21/MLK incident): a
    # holiday-adjacent gap used to be silently DROPPED, which hid a
    # genuinely missing FX trading day behind MLK Day. It is now KEPT with
    # a "holiday" tag - visible in the sidecar/warnings, still skipped by
    # scan_gap_reports' default filter so routine metal-closure gaps
    # (the original task #61 friction) don't nag every scan.
    times = np.sort(np.concatenate([
        pd.date_range("2025-01-20T10:00:00", "2025-01-20T19:45:00", freq="10min").values,
        pd.date_range("2025-01-21T01:00:00", "2025-01-21T10:00:00", freq="10min").values,
    ]))
    gaps = detect_gaps(times)
    assert len(gaps) == 1
    assert gaps[0]["holiday"] == "Martin Luther King Jr. Day"


def test_scan_gap_reports_hides_holiday_tagged_gaps_by_default(tmp_path):
    from python_bridge.tick_cache import scan_gap_reports
    import json as _json

    holiday_only = {"symbol": "XAUUSD", "gaps": [
        {"start": "2025-01-20T19:45:00", "end": "2025-01-21T01:00:00",
         "duration_hours": 5.25, "holiday": "Martin Luther King Jr. Day"}]}
    real_hole = {"symbol": "EURCHF", "gaps": [
        {"start": "2025-03-10T10:00:00", "end": "2025-03-10T15:00:00", "duration_hours": 5.0}]}
    (tmp_path / "a.parquet.quality.json").write_text(_json.dumps(holiday_only), encoding="utf-8")
    (tmp_path / "b.parquet.quality.json").write_text(_json.dumps(real_hole), encoding="utf-8")

    default = scan_gap_reports(cache_dir=str(tmp_path))
    assert [q["symbol"] for q in default] == ["EURCHF"]
    with_holiday = scan_gap_reports(cache_dir=str(tmp_path), include_holiday=True)
    assert sorted(q["symbol"] for q in with_holiday) == ["EURCHF", "XAUUSD"]


def test_gap_far_from_any_holiday_still_flagged():
    times = _times("2025-03-10T10:00:00", "2025-03-10T15:00:00")
    assert len(detect_gaps(times)) == 1


def test_trading_seconds_excludes_weekend():
    # one full calendar week: 5 trading days should dominate, not 7
    start = datetime(2025, 6, 2)  # Monday
    end = datetime(2025, 6, 9)    # next Monday
    seconds = _trading_seconds(start, end)
    total = (end - start).total_seconds()
    assert seconds < total
    assert seconds > 4.5 * 24 * 3600  # roughly 5 trading days survive


def test_quality_from_gaps_bad_data_percent():
    date_from = datetime(2025, 6, 3, 0, 0, 0)
    date_to = datetime(2025, 6, 3, 12, 0, 0)  # 12h trading window, no weekend inside
    gaps = [{"start": "2025-06-03T05:00:00", "end": "2025-06-03T07:00:00", "duration_hours": 2.0}]
    q = _quality_from_gaps("EURUSD", gaps, date_from, date_to)
    assert q["gaps"] == gaps
    assert q["symbol"] == "EURUSD"
    # 2h hole out of a 12h trading window -> ~16.67%
    assert abs(q["bad_data_percent"] - (2.0 / 12.0 * 100.0)) < 0.5


def test_quality_from_gaps_clips_to_window():
    date_from = datetime(2025, 6, 3, 6, 0, 0)
    date_to = datetime(2025, 6, 3, 12, 0, 0)  # 6h window
    # gap starts before the window and ends inside it - only the overlap counts
    gaps = [{"start": "2025-06-03T04:00:00", "end": "2025-06-03T07:00:00", "duration_hours": 3.0}]
    q = _quality_from_gaps("EURUSD", gaps, date_from, date_to)
    # overlap is 06:00-07:00 = 1h out of a 6h window -> ~16.67%
    assert abs(q["bad_data_percent"] - (1.0 / 6.0 * 100.0)) < 0.5


def test_no_gaps_zero_bad_data_percent():
    date_from = datetime(2025, 6, 3, 0, 0, 0)
    date_to = datetime(2025, 6, 3, 12, 0, 0)
    q = _quality_from_gaps("EURUSD", [], date_from, date_to)
    assert q["gaps"] == []
    assert q["bad_data_percent"] == 0.0


def test_load_or_fetch_writes_quality_sidecar_and_attempts_topup(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 6, 3), datetime(2025, 6, 3, 12)

    # a midweek hole 05:00-07:00, plus a second fetch call (the top-up
    # attempt) that successfully fills it
    initial = pd.DataFrame({
        "time": _msify(list(pd.date_range("2025-06-03T00:00:00", "2025-06-03T05:00:00", freq="1h"))
                       + list(pd.date_range("2025-06-03T07:00:00", "2025-06-03T12:00:00", freq="1h"))),
        "bid": [1.1] * 12, "ask": [1.1002] * 12,
    })
    fill = pd.DataFrame({
        "time": [pd.Timestamp("2025-06-03T05:30:00"), pd.Timestamp("2025-06-03T06:30:00")],
        "bid": [1.1, 1.1], "ask": [1.1002, 1.1002],
    })

    with patch("python_bridge.mt5_feed.fetch_ticks_range", side_effect=[initial, fill]) as mock_fetch:
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)
        assert mock_fetch.call_count == 2  # initial fetch + one top-up retry

    quality = tick_cache.load_quality(symbol, date_from, date_to, cache_dir)
    assert quality is not None
    assert quality["gaps"] == []  # the top-up filled the only hole
    assert quality["bad_data_percent"] == 0.0


def test_load_quality_returns_none_when_never_fetched(tmp_path):
    cache_dir = str(tmp_path)
    assert tick_cache.load_quality("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2), cache_dir) is None


# --- M1 cross-check + synthetic-tick patch flow (2026-07-11, user request) -

def _fake_m1_bars(start, count, spread=20):
    times = pd.date_range(start, periods=count, freq="1min")
    base = 1.1000 + np.arange(count) * 0.0001
    return pd.DataFrame({
        "time": (times.astype("int64") // 10**9),  # epoch seconds, like mt5_feed.fetch_rates_range
        "open": base, "high": base + 0.0003, "low": base - 0.0002, "close": base + 0.0001,
        "spread": [spread] * count,
    })


def test_gaps_with_m1_coverage_counts_bars_inside_gap():
    gap = {"start": "2025-06-03T05:00:00", "end": "2025-06-03T05:10:00", "duration_hours": 0.17}
    bars = _fake_m1_bars("2025-06-03T04:55:00", 20)  # covers 04:55..05:14
    annotated = tick_cache.gaps_with_m1_coverage([gap], bars)
    assert annotated[0]["m1_bars"] == 9  # strictly between 05:00 and 05:10


def test_gaps_with_m1_coverage_zero_when_no_bars():
    gap = {"start": "2025-06-03T05:00:00", "end": "2025-06-03T05:10:00", "duration_hours": 0.17}
    assert tick_cache.gaps_with_m1_coverage([gap], None)[0]["m1_bars"] == 0
    empty = pd.DataFrame({"time": [], "open": [], "high": [], "low": [], "close": [], "spread": []})
    assert tick_cache.gaps_with_m1_coverage([gap], empty)[0]["m1_bars"] == 0


def test_synthesize_ohlc_ticks_four_per_bar_with_spread():
    bars = _fake_m1_bars("2025-06-03T05:00:00", 2, spread=20)
    point_size = 0.00001
    ticks = tick_cache.synthesize_ohlc_ticks(bars, point_size)
    assert len(ticks) == 8
    first = ticks.iloc[0]
    assert first["bid"] == bars.iloc[0]["open"]
    assert abs(first["ask"] - (first["bid"] + 20 * point_size)) < 1e-9
    # 4 ticks span the minute at 0/15/30/45s
    assert (ticks["time"].iloc[:4] - ticks["time"].iloc[0]).dt.total_seconds().tolist() == [0, 15, 30, 45]


def test_synthesize_ohlc_ticks_falls_back_to_default_spread_when_zero():
    bars = _fake_m1_bars("2025-06-03T05:00:00", 1, spread=0)
    ticks = tick_cache.synthesize_ohlc_ticks(bars, point_size=0.00001, fallback_spread_points=30)
    assert abs((ticks.iloc[0]["ask"] - ticks.iloc[0]["bid"]) - 30 * 0.00001) < 1e-9


def test_apply_gap_patch_fills_hole_updates_sidecars_and_logs(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 6, 3), datetime(2025, 6, 3, 12)

    # a real hole 05:00-07:00 (2h, above the 60min threshold), with M1 bars
    # available to fill it
    times = list(pd.date_range("2025-06-03T00:00:00", "2025-06-03T05:00:00", freq="1h")) \
        + list(pd.date_range("2025-06-03T07:00:00", "2025-06-03T12:00:00", freq="1h"))
    initial = pd.DataFrame({"time": times, "bid": [1.1] * len(times), "ask": [1.1002] * len(times)})
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=initial):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)

    quality = tick_cache.load_quality(symbol, date_from, date_to, cache_dir)
    assert len(quality["gaps"]) == 1
    gap = quality["gaps"][0]

    bars = _fake_m1_bars("2025-06-03T05:00:00", 120)  # covers the whole hole
    n_used = tick_cache.apply_gap_patch(symbol, date_from, date_to, gap, bars, point_size=0.00001,
                                         cache_dir=cache_dir, approved_by="test")
    assert n_used > 0

    refreshed = tick_cache.load_quality(symbol, date_from, date_to, cache_dir)
    assert refreshed["gaps"] == []  # hole is gone
    assert refreshed["synthetic_ticks_used"] is True
    assert len(refreshed["synthetic_patches"]) == 1
    assert refreshed["synthetic_patches"][0]["bars_used"] == n_used

    # the mmap sidecars were rebuilt, not left stale
    ticks = tick_cache.load_or_fetch_mmap(symbol, date_from, date_to, cache_dir)
    assert len(ticks) == len(initial) + n_used * 4

    log_path = os.path.join(cache_dir, "PATCH_LOG.md")
    assert os.path.exists(log_path)
    with open(log_path, encoding="utf-8") as f:
        assert "EURUSD" in f.read()


def test_apply_gap_patch_raises_when_no_bars_cover_the_gap(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 6, 3), datetime(2025, 6, 3, 12)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)
    gap = {"start": "2025-06-03T05:00:00", "end": "2025-06-03T05:10:00", "duration_hours": 0.17}
    empty_bars = pd.DataFrame({"time": [], "open": [], "high": [], "low": [], "close": [], "spread": []})
    with pytest.raises(ValueError):
        tick_cache.apply_gap_patch(symbol, date_from, date_to, gap, empty_bars, point_size=0.00001,
                                    cache_dir=cache_dir)


def test_apply_gap_patch_refuses_a_gap_over_the_size_cap(tmp_path):
    """2026-07-13, user request: a multi-day/week hole must never be
    quietly filled with OHLC-M1 synthetic ticks, no matter how much M1
    coverage exists for it - see _MAX_SYNTHETIC_PATCH_HOURS."""
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 6, 1), datetime(2025, 6, 20)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)
    gap = {"start": "2025-06-03T00:00:00", "end": "2025-06-10T00:00:00", "duration_hours": 168.0}
    bars = _fake_m1_bars("2025-06-03T00:00:00", 10080)  # a full week of M1 bars, plenty of coverage
    with pytest.raises(ValueError, match="synthetic-patch cap"):
        tick_cache.apply_gap_patch(symbol, date_from, date_to, gap, bars, point_size=0.00001,
                                    cache_dir=cache_dir)
    # refused BEFORE anything was written - the cache entry is untouched
    refreshed = tick_cache.load_quality(symbol, date_from, date_to, cache_dir)
    assert not refreshed.get("synthetic_ticks_used")


def test_scan_gap_reports_finds_unresolved_windows(tmp_path):
    cache_dir = str(tmp_path)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()):
        tick_cache.load_or_fetch("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2), cache_dir)
    assert tick_cache.scan_gap_reports(cache_dir) == []  # no gaps in the dense fake ticks

    initial = pd.DataFrame({
        "time": _msify(list(pd.date_range("2025-06-03T00:00:00", "2025-06-03T05:00:00", freq="1h"))
                       + list(pd.date_range("2025-06-03T07:00:00", "2025-06-03T12:00:00", freq="1h"))),
        "bid": [1.1] * 12, "ask": [1.1002] * 12,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=initial):
        tick_cache.load_or_fetch("XAUUSD", datetime(2025, 6, 3), datetime(2025, 6, 3, 12), cache_dir)

    reports = tick_cache.scan_gap_reports(cache_dir)
    assert len(reports) == 1
    assert reports[0]["symbol"] == "XAUUSD"


def test_mark_verified_stamps_sidecar(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)

    tick_cache.mark_verified(symbol, date_from, date_to, cache_dir, verified_by="test")

    quality = tick_cache.load_quality(symbol, date_from, date_to, cache_dir)
    assert quality["verified"] is True
    assert quality["verified_by"] == "test"
    assert "verified_at" in quality


def test_mark_verified_raises_when_never_fetched(tmp_path):
    with pytest.raises(ValueError):
        tick_cache.mark_verified("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2), str(tmp_path))


def test_mark_verified_with_a_future_date_to_stamps_the_real_clamped_entry(tmp_path):
    # 2026-07-15 regression: mark_verified() used to compute its write path
    # from the RAW date_to (before _clamp_future), while load_quality() (and
    # therefore assert_data_verified()) always clamps first - a future
    # date_to (e.g. a grace-extended window whose end is past now(), exactly
    # what run_one_trial passes) made mark_verified() silently write the
    # verified stamp to a cache path nothing was ever fetched at, leaving
    # the REAL (clamped-path) .quality.json permanently unverified -
    # UnverifiedDataError kept firing forever, no matter how many times
    # mark_verified() was "successfully" called.
    cache_dir = str(tmp_path)
    symbol, date_from = "EURUSD", datetime(2025, 1, 1)
    future_date_to = datetime.now() + timedelta(days=400)  # clamps to "today"

    # a tape reaching from date_from to the CLAMPED end: the subject here is
    # which path mark_verified() stamps, and since T-241 p.3 a five-tick tape
    # for a 20-month window is itself an (oversized) hole mark_verified would
    # refuse to sign - a different contract, pinned by its own test below
    covering = _fake_ticks_covering(date_from, datetime.now())
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=covering):
        tick_cache.load_or_fetch(symbol, date_from, future_date_to, cache_dir)

    tick_cache.mark_verified(symbol, date_from, future_date_to, cache_dir, verified_by="test")

    quality = tick_cache.load_quality(symbol, date_from, future_date_to, cache_dir)
    assert quality["verified"] is True

    # the exact real-world caller shape: assert_data_verified() must NOT
    # raise once mark_verified() has run, even though every gap is still
    # present in quality["gaps"] - "verified" alone is what silences it.
    quality_with_gap = tick_cache.load_quality(symbol, date_from, future_date_to, cache_dir)
    # small (< the 48h auto-verify ceiling): the verified stamp alone must
    # silence it. An OVERSIZED hole is a separate contract (see
    # test_assert_data_verified_raises_on_oversized_hole_even_when_verified).
    quality_with_gap["gaps"] = [{"start": "x", "end": "y", "duration_hours": 2}]
    tick_cache._write_quality(
        tick_cache._cache_path(symbol, date_from, tick_cache._clamp_future(future_date_to), cache_dir),
        quality_with_gap,
    )
    tick_cache.assert_data_verified(symbol, date_from, future_date_to, cache_dir)  # must not raise

    # no stray sidecar left behind at the unclamped (never-fetched) path
    stray_path = tick_cache._quality_path(tick_cache._cache_path(symbol, date_from, future_date_to, cache_dir))
    assert not os.path.exists(stray_path)


def test_scan_gap_reports_excludes_verified_windows_by_default(tmp_path):
    cache_dir = str(tmp_path)
    initial = pd.DataFrame({
        "time": _msify(list(pd.date_range("2025-06-03T00:00:00", "2025-06-03T05:00:00", freq="1h"))
                       + list(pd.date_range("2025-06-03T07:00:00", "2025-06-03T12:00:00", freq="1h"))),
        "bid": [1.1] * 12, "ask": [1.1002] * 12,
    })
    date_from, date_to = datetime(2025, 6, 3), datetime(2025, 6, 3, 12)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=initial):
        tick_cache.load_or_fetch("XAUUSD", date_from, date_to, cache_dir)

    assert len(tick_cache.scan_gap_reports(cache_dir)) == 1

    tick_cache.mark_verified("XAUUSD", date_from, date_to, cache_dir, verified_by="test")
    assert tick_cache.scan_gap_reports(cache_dir) == []
    assert len(tick_cache.scan_gap_reports(cache_dir, include_verified=True)) == 1


def test_assert_data_verified_passes_clean_window(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2)
    # CLEAN means the tape covers the whole window - five one-second ticks
    # for a 24h window is a 24h hole since T-241 p.3, which is the point of
    # that feature, not a failure of this one
    with patch("python_bridge.mt5_feed.fetch_ticks_range",
               return_value=_fake_ticks_covering(date_from, date_to)):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)

    quality = tick_cache.assert_data_verified(symbol, date_from, date_to, cache_dir)
    assert quality["gaps"] == []


def test_assert_data_verified_REFUSES_when_window_never_loaded():
    """РАЗВЁРНУТО 08.08.2026 по требованию пользователя: «работа тестера
    должна проходить ТОЛЬКО на верифицированных данных, механизм не должен
    допускать данных на веру».

    Здесь стояло обратное: окно без отчёта о качестве ПРОПУСКАЛОСЬ как
    «ничего пока не обнаружено». Обоснование было - load_or_fetch всегда
    пишет отчёт раньше, значит случай недостижим. Это допущение, а не
    проверка: оно держится ровно до первого удаления сайдкара уборкой кэша
    или загрузки окна другим путём, и тогда гейт открывается МОЛЧА.

    Разворот ничего не стоил: из 153 тиковых окон рабочего кэша без отчёта
    оказалось НОЛЬ - то есть недостижимость реальна, а дыра в правиле была
    настоящей."""
    with pytest.raises(tick_cache.UnverifiedDataError):
        tick_cache.assert_data_verified("EURUSD", datetime(2099, 1, 1),
                                        datetime(2099, 1, 2))


def test_assert_data_verified_raises_on_unresolved_unreviewed_gap(tmp_path):
    """2026-07-13, user request (checklist item 6): a window with a real
    unresolved hole that nobody has reviewed must block a tester run, not
    just attach a "warnings" field nobody is required to look at."""
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "XAUUSD", datetime(2025, 6, 3), datetime(2025, 6, 3, 12)
    initial = pd.DataFrame({
        "time": _msify(list(pd.date_range("2025-06-03T00:00:00", "2025-06-03T05:00:00", freq="1h"))
                       + list(pd.date_range("2025-06-03T07:00:00", "2025-06-03T12:00:00", freq="1h"))),
        "bid": [1.1] * 12, "ask": [1.1002] * 12,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=initial):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)

    with pytest.raises(tick_cache.UnverifiedDataError, match="unresolved"):
        tick_cache.assert_data_verified(symbol, date_from, date_to, cache_dir)


def test_assert_data_verified_passes_once_marked_verified(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "XAUUSD", datetime(2025, 6, 3), datetime(2025, 6, 3, 12)
    initial = pd.DataFrame({
        "time": _msify(list(pd.date_range("2025-06-03T00:00:00", "2025-06-03T05:00:00", freq="1h"))
                       + list(pd.date_range("2025-06-03T07:00:00", "2025-06-03T12:00:00", freq="1h"))),
        "bid": [1.1] * 12, "ask": [1.1002] * 12,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=initial):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)

    with pytest.raises(tick_cache.UnverifiedDataError):
        tick_cache.assert_data_verified(symbol, date_from, date_to, cache_dir)

    tick_cache.mark_verified(symbol, date_from, date_to, cache_dir, verified_by="test")
    quality = tick_cache.assert_data_verified(symbol, date_from, date_to, cache_dir)
    assert quality["verified"] is True


def test_assert_data_verified_passes_once_gap_is_synthetic_patched(tmp_path):
    """A patched gap is removed from quality["gaps"] by apply_gap_patch
    itself (see its docstring) - the gate must not additionally demand a
    separate verified stamp for something already fixed."""
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 6, 3), datetime(2025, 6, 3, 12)
    # ПЛОТНЫЙ ряд, а не почасовой: apply_gap_patch достраивает дыру тиками
    # из M1-баров, и они ровные по секундам. При 12 настоящих тиках 120
    # синтетических перевешивают, запись становится «секундной» и гейт её
    # отвергает - артефакт масштаба теста, которого в жизни нет (в реальном
    # окне настоящих тиков миллионы). Минутный шаг возвращает пропорцию к
    # реальной, а проверяемое поведение - дыра, заплатка, снятие дыры -
    # остаётся тем же.
    times = _msify(list(pd.date_range("2025-06-03T00:00:00", "2025-06-03T05:00:00", freq="1min"))
                   + list(pd.date_range("2025-06-03T07:00:00", "2025-06-03T12:00:00", freq="1min")))
    initial = pd.DataFrame({"time": times, "bid": [1.1] * len(times), "ask": [1.1002] * len(times)})
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=initial):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)

    with pytest.raises(tick_cache.UnverifiedDataError):
        tick_cache.assert_data_verified(symbol, date_from, date_to, cache_dir)

    gap = tick_cache.load_quality(symbol, date_from, date_to, cache_dir)["gaps"][0]
    bars = _fake_m1_bars("2025-06-03T05:00:00", 120)
    tick_cache.apply_gap_patch(symbol, date_from, date_to, gap, bars, point_size=0.00001,
                                cache_dir=cache_dir, approved_by="test")

    quality = tick_cache.assert_data_verified(symbol, date_from, date_to, cache_dir)
    assert quality["gaps"] == []


# --- fail-loud on month-scale holes (2026-07-25, USDJPY 2-month-hole incident,
# core #108 UPDATE 46: a 1498h hole was auto-mark_verified'd and then silenced)

def _write_quality_with_gaps(symbol, date_from, date_to, cache_dir, gaps, **extra):
    """Fetch a clean window then overwrite its sidecar with hand-built gaps -
    lets these tests pin the ceiling behavior without synthesizing month-long
    tick frames."""
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)
    q = tick_cache.load_quality(symbol, date_from, date_to, cache_dir)
    q["gaps"] = gaps
    q.update(extra)
    tick_cache._write_quality(tick_cache._cache_path(symbol, date_from, date_to, cache_dir), q)


_OVERSIZED_GAP = [{"start": "2024-11-01T00:00:00", "end": "2025-01-02T10:00:00",
                   "duration_hours": 1498.0}]


def test_mark_verified_refuses_oversized_hole_without_allow_large(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "USDJPY", datetime(2024, 7, 1), datetime(2025, 7, 1)
    _write_quality_with_gaps(symbol, date_from, date_to, cache_dir, _OVERSIZED_GAP)
    with pytest.raises(tick_cache.LargeHoleError, match="auto-verify ceiling"):
        tick_cache.mark_verified(symbol, date_from, date_to, cache_dir, verified_by="test")


def test_mark_verified_allow_large_sets_accepted_incomplete(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "USDJPY", datetime(2024, 7, 1), datetime(2025, 7, 1)
    _write_quality_with_gaps(symbol, date_from, date_to, cache_dir, _OVERSIZED_GAP)
    tick_cache.mark_verified(symbol, date_from, date_to, cache_dir,
                             verified_by="test", allow_large=True)
    q = tick_cache.load_quality(symbol, date_from, date_to, cache_dir)
    assert q["verified"] is True and q["accepted_incomplete"] is True
    # a consciously-accepted incomplete window must then pass the gate
    tick_cache.assert_data_verified(symbol, date_from, date_to, cache_dir)


def test_assert_data_verified_raises_on_oversized_hole_even_when_verified(tmp_path):
    """THE regression for the incident: a verified stamp must NOT silence a
    month-scale hole. Reproduces the exact on-disk shape year_verify_campaign
    left for USDJPY - verified:true, verified_by set, oversized gap, no
    accepted_incomplete."""
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "USDJPY", datetime(2024, 7, 1), datetime(2025, 7, 1)
    _write_quality_with_gaps(symbol, date_from, date_to, cache_dir, _OVERSIZED_GAP,
                             verified=True, verified_by="year_verify_campaign")
    with pytest.raises(tick_cache.UnverifiedDataError, match="ceiling"):
        tick_cache.assert_data_verified(symbol, date_from, date_to, cache_dir)


def test_holiday_extended_weekend_is_not_a_defect(tmp_path):
    """The ceiling must not misfire on legitimate year-end market closures:
    the Fri-2023-12-22..Tue ~82h Christmas closure (and its New-Year twin)
    sits 3 days off the holiday date, so a +-1-day tag misses it - without
    the live 3-day holiday re-check + closure-duration allowance it would be
    reclassified as a defect and block the whole FX fleet (core #108 UPDATE
    46 follow-up)."""
    xmas = [{"start": "2023-12-22T23:54:00", "end": "2023-12-26T10:00:00", "duration_hours": 82.0}]
    nye = [{"start": "2023-12-29T23:54:00", "end": "2024-01-02T09:59:00", "duration_hours": 82.0}]
    assert tick_cache._oversized_non_holiday_gaps(xmas) == []
    assert tick_cache._oversized_non_holiday_gaps(nye) == []
    # a month-scale hole that merely STARTS near a holiday is still a defect
    fake = [{"start": "2023-12-24T00:00:00", "end": "2024-02-25T00:00:00", "duration_hours": 1500.0}]
    assert len(tick_cache._oversized_non_holiday_gaps(fake)) == 1

    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "CHFJPY", datetime(2023, 12, 1), datetime(2024, 1, 15)
    _write_quality_with_gaps(symbol, date_from, date_to, cache_dir, xmas, verified=True, verified_by="user")
    # a human-verified holiday closure must keep passing the gate, stamp intact
    tick_cache.assert_data_verified(symbol, date_from, date_to, cache_dir)


def test_small_hole_still_silenced_by_verified_stamp(tmp_path):
    """The ceiling must not over-reach: an ordinary sub-48h hole a human
    reviewed is still accepted by a bare mark_verified, exactly as before."""
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2)
    small = [{"start": "2025-01-01T05:00:00", "end": "2025-01-01T08:00:00", "duration_hours": 3.0}]
    _write_quality_with_gaps(symbol, date_from, date_to, cache_dir, small)
    tick_cache.mark_verified(symbol, date_from, date_to, cache_dir, verified_by="test")
    tick_cache.assert_data_verified(symbol, date_from, date_to, cache_dir)  # must not raise


# --- weekly top-up (2026-07-11, user request) -------------------------------

def test_top_up_falls_back_to_fresh_fetch_when_no_prior_window(tmp_path):
    cache_dir = str(tmp_path)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()) as mock_fetch:
        df = tick_cache.top_up("EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2), cache_dir)
    assert mock_fetch.call_count == 1
    assert len(df) == 5


def test_top_up_noop_when_already_covered(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2)
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)

    with patch("python_bridge.mt5_feed.fetch_ticks_range") as mock_fetch:
        tick_cache.top_up(symbol, date_from, date_to, cache_dir)
        mock_fetch.assert_not_called()


def test_top_up_extends_prior_window_with_only_the_delta(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from = "EURUSD", datetime(2025, 6, 1)
    old_to = datetime(2025, 6, 8)
    new_to = datetime(2025, 6, 15)

    old_ticks = pd.DataFrame({
        "time": pd.date_range("2025-06-01", "2025-06-07T23:00:00", freq="1h"),
        "bid": 1.1, "ask": 1.1002,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=old_ticks):
        tick_cache.load_or_fetch(symbol, date_from, old_to, cache_dir)

    delta_ticks = pd.DataFrame({
        "time": pd.date_range("2025-06-08", "2025-06-14T23:00:00", freq="1h"),
        "bid": 1.15, "ask": 1.1502,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=delta_ticks) as mock_fetch:
        merged = tick_cache.top_up(symbol, date_from, new_to, cache_dir)
        assert mock_fetch.call_count == 1
        called_symbol, called_start, called_end = mock_fetch.call_args[0]
        assert called_symbol == symbol
        assert called_start < old_to  # padded a bit before the old edge
        assert called_end == new_to

    assert len(merged) == len(old_ticks) + len(delta_ticks)
    assert tick_cache.is_cached(symbol, date_from, new_to, cache_dir)
    # the shorter, superseded entry is still there by default
    assert tick_cache.is_cached(symbol, date_from, old_to, cache_dir)


def test_top_up_prune_prior_removes_superseded_entry(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from = "EURUSD", datetime(2025, 6, 1)
    old_to, new_to = datetime(2025, 6, 8), datetime(2025, 6, 15)

    old_ticks = pd.DataFrame({"time": pd.date_range("2025-06-01", "2025-06-07T23:00:00", freq="1h"),
                              "bid": 1.1, "ask": 1.1002})
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=old_ticks):
        tick_cache.load_or_fetch(symbol, date_from, old_to, cache_dir)

    delta_ticks = pd.DataFrame({"time": pd.date_range("2025-06-08", "2025-06-14T23:00:00", freq="1h"),
                                "bid": 1.15, "ask": 1.1502})
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=delta_ticks):
        tick_cache.top_up(symbol, date_from, new_to, cache_dir, prune_prior=True)

    assert not tick_cache.is_cached(symbol, date_from, old_to, cache_dir)
    assert tick_cache.is_cached(symbol, date_from, new_to, cache_dir)


def test_top_up_detects_gap_straddling_the_old_new_join(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from = "EURUSD", datetime(2025, 6, 1)
    old_to, new_to = datetime(2025, 6, 8), datetime(2025, 6, 15)

    # old window's last tick is 2h before old_to; delta's first tick is 3h
    # after old_to - a 5h hole straddling the join, only visible once merged
    old_ticks = pd.DataFrame({
        "time": pd.date_range("2025-06-01", periods=20, freq="1h"),
        "bid": 1.1, "ask": 1.1002,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=old_ticks):
        tick_cache.load_or_fetch(symbol, date_from, old_to, cache_dir)

    delta_ticks = pd.DataFrame({
        "time": pd.date_range(old_to + pd.Timedelta(hours=3), new_to, freq="1h"),
        "bid": 1.15, "ask": 1.1502,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", side_effect=[delta_ticks, pd.DataFrame(columns=["time", "bid", "ask"])]):
        tick_cache.top_up(symbol, date_from, new_to, cache_dir)

    quality = tick_cache.load_quality(symbol, date_from, new_to, cache_dir)
    assert len(quality["gaps"]) == 1


def test_ensure_all_quality_computed_backfills_old_cache_entries(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "XAUUSD", datetime(2025, 6, 3), datetime(2025, 6, 3, 12)
    times = list(pd.date_range("2025-06-03T00:00:00", "2025-06-03T05:00:00", freq="1h")) \
        + list(pd.date_range("2025-06-03T07:00:00", "2025-06-03T12:00:00", freq="1h"))
    df = pd.DataFrame({"time": times, "bid": [1.1] * len(times), "ask": [1.1002] * len(times)})
    path = tick_cache._cache_path(symbol, date_from, date_to, cache_dir)
    os.makedirs(cache_dir, exist_ok=True)
    df.to_parquet(path, index=False)  # simulates a cache entry from before this feature existed

    assert tick_cache.load_quality(symbol, date_from, date_to, cache_dir) is None

    n = tick_cache.ensure_all_quality_computed(cache_dir)
    assert n == 1

    quality = tick_cache.load_quality(symbol, date_from, date_to, cache_dir)
    assert quality is not None
    assert quality["symbol"] == symbol
    assert len(quality["gaps"]) == 1

    assert tick_cache.ensure_all_quality_computed(cache_dir) == 0  # idempotent, nothing left to backfill


# ---- concurrent fetch lock (2026-07-13) ------------------------------------
# Real risk this covers: AdaptiveScheduler dispatches each local job as its
# OWN subprocess, so N jobs racing a cache MISS for the same window would
# otherwise each independently call mt5_feed.fetch_ticks_range - hammering
# MT5's IPC connection and writing the same destination file concurrently.
# Threads (not real subprocesses) are used here to simulate the race - the
# lock itself is an OS-level file (O_CREAT|O_EXCL), so it behaves identically
# regardless of whether callers are threads or separate processes.

def test_concurrent_load_or_fetch_only_fetches_once(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2)
    call_count = 0
    call_lock = threading.Lock()

    def _slow_fetch(*args, **kwargs):
        nonlocal call_count
        with call_lock:
            call_count += 1
        time.sleep(0.3)  # long enough for the other threads to hit the lock, not the cache hit
        return _fake_ticks()

    results = []
    errors = []

    def _worker():
        try:
            results.append(tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir))
        except Exception as e:  # noqa: BLE001 - surfaced via `errors` below, not silently swallowed
            errors.append(e)

    with patch("python_bridge.mt5_feed.fetch_ticks_range", side_effect=_slow_fetch):
        threads = [threading.Thread(target=_worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

    assert not errors, f"worker(s) raised: {errors}"
    assert call_count == 1, f"expected exactly one real fetch, got {call_count}"
    assert len(results) == 8
    for df in results:
        pd.testing.assert_frame_equal(df.reset_index(drop=True), results[0].reset_index(drop=True))
    # lock file must not survive a successful fetch
    lock_path = tick_cache._cache_path(symbol, date_from, date_to, cache_dir) + ".fetching"
    assert not os.path.exists(lock_path)


def test_stale_fetch_lock_is_reclaimed(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2)
    path = tick_cache._cache_path(symbol, date_from, date_to, cache_dir)
    lock_path = path + ".fetching"
    os.makedirs(cache_dir, exist_ok=True)
    open(lock_path, "w").close()
    # backdate the lock past the staleness threshold - simulates a fetch
    # that crashed (kill -9, power loss) without cleaning up after itself
    stale_time = time.time() - tick_cache._FETCH_LOCK_STALE_SEC - 1
    os.utime(lock_path, (stale_time, stale_time))

    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()) as mock_fetch:
        df = tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)
        assert mock_fetch.call_count == 1

    assert not df.empty
    assert not os.path.exists(lock_path)


def test_load_or_fetch_clamps_future_date_to_now(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from = "EURUSD", datetime(2025, 1, 1)
    future_date_to = datetime.now() + timedelta(days=21)

    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=_fake_ticks()) as mock_fetch:
        tick_cache.load_or_fetch(symbol, date_from, future_date_to, cache_dir)
        called_date_to = mock_fetch.call_args[0][2]

    assert called_date_to <= datetime.now()
    assert called_date_to != future_date_to


def test_future_clamp_rounds_to_the_day_for_a_stable_cache_key(tmp_path):
    """Real bug caught before it shipped (2026-07-13): a raw datetime.now()
    clamp gives every caller a DIFFERENT microsecond-precision value, so N
    concurrent jobs racing the same nominal window (all passed date_to=
    today) would each compute their own cache key and defeat the fetch
    lock's whole point - every job thinks it's the first to ask. Two calls
    a few milliseconds apart (simulating concurrent callers) must resolve
    to the exact same cache path. Day-granularity (not hour - a first
    attempt at hour-rounding still missed live, between warming the cache
    and launching the real batch across an hour boundary) also means a
    cache warmed earlier today and used later today still hits."""
    cache_dir = str(tmp_path)
    symbol, date_from = "EURUSD", datetime(2025, 1, 1)

    path_a = tick_cache._cache_path(symbol, date_from, tick_cache._clamp_future(datetime.now() + timedelta(days=21)), cache_dir)
    path_b = tick_cache._cache_path(symbol, date_from, tick_cache._clamp_future(datetime.now() + timedelta(days=21)), cache_dir)

    assert path_a == path_b


# ---- manual MT5 csv export import (2026-07-13, user request) --------------

_CSV_HEADER = "<DATE>\t<TIME>\t<BID>\t<ASK>\t<LAST>\t<VOLUME>\t<FLAGS>\n"


def _write_mt5_csv(path: str, rows: list[tuple]) -> None:
    """rows: (date_str, time_str, bid_or_none, ask_or_none) - matches the
    real export's shape where a tick often only carries one side."""
    with open(path, "w", encoding="utf-8") as f:
        f.write(_CSV_HEADER)
        for date_s, time_s, bid, ask in rows:
            bid_s = "" if bid is None else str(bid)
            ask_s = "" if ask is None else str(ask)
            f.write(f"{date_s}\t{time_s}\t{bid_s}\t{ask_s}\t\t\t6\n")


def test_parse_mt5_csv_export_forward_fills_missing_side(tmp_path):
    csv_path = os.path.join(str(tmp_path), "export.csv")
    _write_mt5_csv(csv_path, [
        ("2025.08.01", "00:00:00.100", 1.10001, 1.10010),  # both sides
        ("2025.08.01", "00:00:00.200", 1.10002, None),      # bid moved, ask carries forward
        ("2025.08.01", "00:00:00.300", None, 1.10012),      # ask moved, bid carries forward
    ])

    df = tick_cache.parse_mt5_csv_export(csv_path)

    assert len(df) == 3
    assert list(df["bid"]) == [1.10001, 1.10002, 1.10002]
    assert list(df["ask"]) == [1.10010, 1.10010, 1.10012]
    assert df["time"].is_monotonic_increasing


def test_parse_mt5_csv_export_drops_rows_before_either_side_ever_seen(tmp_path):
    csv_path = os.path.join(str(tmp_path), "export.csv")
    _write_mt5_csv(csv_path, [
        ("2025.08.01", "00:00:00.100", None, 1.10010),  # bid never seen yet - unusable
        ("2025.08.01", "00:00:00.200", 1.10002, None),
    ])

    df = tick_cache.parse_mt5_csv_export(csv_path)

    assert len(df) == 1
    assert df["bid"].iloc[0] == 1.10002
    assert df["ask"].iloc[0] == 1.10010  # forward-filled from the dropped row - still correct


def test_import_csv_export_creates_a_new_cache_entry_when_none_exists(tmp_path):
    cache_dir = str(tmp_path)
    csv_path = os.path.join(cache_dir, "export.csv")
    _write_mt5_csv(csv_path, [
        ("2025.08.01", "00:00:00.100", 1.1, 1.1002),
        ("2025.08.01", "00:00:01.100", 1.1001, 1.1003),
    ])

    result = tick_cache.import_csv_export("EURUSD", csv_path, datetime(2025, 8, 1), datetime(2025, 8, 2),
                                           source_utc_offset_hours=2.0, cache_dir=cache_dir)

    assert result["total_ticks"] == 2
    assert result["csv_ticks"] == 2
    assert result["source_utc_offset_hours"] == 2.0
    assert result["utc_offset_warning"] is None
    df = tick_cache.load_or_fetch("EURUSD", datetime(2025, 8, 1), datetime(2025, 8, 2), cache_dir)
    assert len(df) == 2


def test_import_csv_export_replaces_only_the_overlapping_span(tmp_path):
    """The whole point of the overlap-tolerant merge: importing a csv for
    a NARROW sub-span must not touch cached ticks outside that span."""
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 8, 1), datetime(2025, 8, 10)
    existing = pd.DataFrame({
        "time": pd.to_datetime(["2025-08-01T00:00:00", "2025-08-05T00:00:00", "2025-08-09T00:00:00"]),
        "bid": [1.10, 1.11, 1.12], "ask": [1.1002, 1.1102, 1.1202],
    })
    path = tick_cache._cache_path(symbol, date_from, date_to, cache_dir)
    existing.to_parquet(path, index=False)

    csv_path = os.path.join(cache_dir, "export.csv")
    _write_mt5_csv(csv_path, [
        ("2025.08.04", "12:00:00.000", 1.115, 1.1152),  # a corrected/new tick inside 08-05's neighborhood
        ("2025.08.05", "12:00:00.000", 1.116, 1.1162),
    ])

    result = tick_cache.import_csv_export(symbol, csv_path, date_from, date_to,
                                           source_utc_offset_hours=2.0, cache_dir=cache_dir)

    merged = pd.read_parquet(path)
    # 08-01 and 08-09 (outside the csv's 08-04..08-05 span) survive untouched;
    # the original 08-05T00:00:00 row is REPLACED (it falls inside the csv span)
    assert "2025-08-01 00:00:00" in merged["time"].astype(str).values
    assert "2025-08-09 00:00:00" in merged["time"].astype(str).values
    assert 1.11 not in merged["bid"].values  # the old 08-05T00:00:00 tick is gone
    assert result["total_ticks"] == 4  # 08-01 + 08-09 (kept) + 2 new csv ticks


def test_import_csv_export_rejects_an_empty_csv(tmp_path):
    cache_dir = str(tmp_path)
    csv_path = os.path.join(cache_dir, "empty.csv")
    _write_mt5_csv(csv_path, [])

    with pytest.raises(ValueError, match="zero usable ticks"):
        tick_cache.import_csv_export("EURUSD", csv_path, datetime(2025, 8, 1), datetime(2025, 8, 2),
                                      source_utc_offset_hours=2.0, cache_dir=cache_dir)


def test_import_csv_export_records_offset_and_warns_on_mismatch(tmp_path):
    cache_dir = str(tmp_path)
    csv_path = os.path.join(cache_dir, "export.csv")
    _write_mt5_csv(csv_path, [
        ("2025.08.01", "00:00:00.100", 1.1, 1.1002),
    ])

    result = tick_cache.import_csv_export(
        "EURUSD", csv_path, datetime(2025, 8, 1), datetime(2025, 8, 2),
        source_utc_offset_hours=5.0, expected_broker_utc_offset_hours=2.0, cache_dir=cache_dir)

    assert result["source_utc_offset_hours"] == 5.0
    assert result["utc_offset_warning"] is not None
    assert "5.0" in result["utc_offset_warning"] and "2.0" in result["utc_offset_warning"]

    quality_path = tick_cache._cache_path("EURUSD", datetime(2025, 8, 1), datetime(2025, 8, 2), cache_dir) \
        + ".quality.json"
    with open(quality_path, encoding="utf-8") as f:
        quality = json.load(f)
    assert quality["source_utc_offset_hours"] == 5.0


def test_import_csv_export_no_warning_when_expected_offset_not_given(tmp_path):
    """None (not-checked) must stay silent, not a false-positive mismatch."""
    cache_dir = str(tmp_path)
    csv_path = os.path.join(cache_dir, "export.csv")
    _write_mt5_csv(csv_path, [
        ("2025.08.01", "00:00:00.100", 1.1, 1.1002),
    ])

    result = tick_cache.import_csv_export(
        "EURUSD", csv_path, datetime(2025, 8, 1), datetime(2025, 8, 2),
        source_utc_offset_hours=5.0, cache_dir=cache_dir)

    assert result["utc_offset_warning"] is None


# ---- M5 tick_volume cross-check (2026-07-13, user request) ----------------

def _make_cached_ticks(cache_dir, symbol, date_from, date_to, times):
    path = tick_cache._cache_path(symbol, date_from, date_to, cache_dir)
    df = pd.DataFrame({"time": pd.to_datetime(times), "bid": 1.1, "ask": 1.1002})
    df.to_parquet(path, index=False)
    return path


def _m5_bars(month_start: str, n_bars: int, tick_volume: int):
    times = pd.date_range(month_start, periods=n_bars, freq="5min")
    return pd.DataFrame({"time": (times.astype("int64") // 10**9), "tick_volume": tick_volume})


def test_cross_check_tick_density_flags_a_thinned_month(tmp_path):
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 8, 1), datetime(2025, 10, 1)
    # healthy August: 1,000,000 ticks vs M5 tick_volume ~850,000 (85% ratio - healthy)
    # thinned September: 500,000 ticks vs M5 tick_volume ~1,000,000 (50% ratio - suspect)
    aug_times = pd.date_range("2025-08-01", "2025-08-02", periods=1_000_000)
    sep_times = pd.date_range("2025-09-01", "2025-09-02", periods=500_000)
    _make_cached_ticks(cache_dir, symbol, date_from, date_to, list(aug_times) + list(sep_times))

    aug_bars = _m5_bars("2025-08-01", 100, 8_500)   # sums to 850,000
    sep_bars = _m5_bars("2025-09-01", 100, 10_000)  # sums to 1,000,000
    fake_bars = pd.concat([aug_bars, sep_bars], ignore_index=True)

    with patch("python_bridge.mt5_feed.fetch_rates_range", return_value=fake_bars):
        report = tick_cache.cross_check_tick_density(symbol, date_from, date_to, cache_dir)

    by_month = {r["month"]: r for r in report}
    assert by_month["2025-08"]["suspect"] is False
    assert by_month["2025-08"]["ratio"] == pytest.approx(1_000_000 / 850_000, abs=0.01)
    assert by_month["2025-09"]["suspect"] is True
    assert by_month["2025-09"]["ratio"] == pytest.approx(500_000 / 1_000_000, abs=0.01)


def test_cross_check_tick_density_not_suspect_when_m5_bars_unavailable(tmp_path):
    """A month with zero M5 tick_volume (e.g. the maxbars limitation for
    old ranges - see mt5_feed._check_maxbars()) has nothing to compare
    against - must not be reported as suspect (a false positive)."""
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2022, 6, 1), datetime(2022, 7, 1)
    _make_cached_ticks(cache_dir, symbol, date_from, date_to,
                        list(pd.date_range("2022-06-01", "2022-06-02", periods=1000)))

    with patch("python_bridge.mt5_feed.fetch_rates_range",
               return_value=pd.DataFrame({"time": [], "tick_volume": []})):
        report = tick_cache.cross_check_tick_density(symbol, date_from, date_to, cache_dir)

    assert report[0]["m5_tick_volume"] == 0
    assert report[0]["ratio"] is None
    assert report[0]["suspect"] is False


def test_cross_check_tick_density_raises_cache_miss_when_never_fetched(tmp_path):
    with patch("python_bridge.mt5_feed.fetch_rates_range"):
        with pytest.raises(tick_cache.CacheMiss):
            tick_cache.cross_check_tick_density("EURUSD", datetime(2025, 8, 1), datetime(2025, 9, 1), str(tmp_path))


def test_repair_window_holes_reports_progress(tmp_path):
    """The hole-backfill path must emit a live progress line per gap so the
    tick manager / GUI shows the download is actually working (2026-07-25)."""
    cache_dir = str(tmp_path)
    symbol, date_from, date_to = "EURUSD", datetime(2025, 6, 3), datetime(2025, 6, 3, 12)
    # a window WITH a non-holiday hole (05:00->07:00 missing)
    holed = pd.DataFrame({
        "time": _msify(list(pd.date_range("2025-06-03T00:00:00", "2025-06-03T05:00:00", freq="1h"))
                       + list(pd.date_range("2025-06-03T07:00:00", "2025-06-03T12:00:00", freq="1h"))),
        "bid": [1.1] * 12, "ask": [1.1002] * 12,
    })
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=holed):
        tick_cache.load_or_fetch(symbol, date_from, date_to, cache_dir)

    fill = pd.DataFrame({"time": list(pd.date_range("2025-06-03T05:00:00", "2025-06-03T07:00:00", freq="15min")),
                         "bid": [1.1] * 9, "ask": [1.1002] * 9})
    msgs = []
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=fill):
        rep = tick_cache.repair_window_holes(symbol, date_from, date_to, cache_dir,
                                             progress_cb=msgs.append)
    assert any("добивка дыр" in m for m in msgs), f"no progress emitted: {msgs}"
    assert rep["attempted"], "should have attempted at least one non-holiday hole"


def test_repair_window_holes_falls_back_to_covering_window(tmp_path):
    """A window fetched with date_to=now() stores a full-datetime cache key
    (e.g. ..T03:13:29.568466) that a date-level repair request can never
    re-hash - repair_window_holes must fall back to the covering cached
    window instead of CacheMiss (2026-07-27: the AUDUSD 1464h-hole repair
    failed exactly this way while the hole was live)."""
    cache_dir = str(tmp_path)
    symbol = "EURUSD"
    fetched_to = datetime(2025, 6, 5, 3, 13, 29, 568466)  # a "now()"-style tail
    holed = pd.DataFrame({
        "time": list(pd.date_range("2025-06-01T00:00:00", "2025-06-03T05:00:00", freq="1h"))
                + list(pd.date_range("2025-06-03T07:00:00", "2025-06-05T03:00:00", freq="1h")),
    })
    holed["bid"] = 1.1
    holed["ask"] = 1.1002
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=holed):
        tick_cache.load_or_fetch(symbol, datetime(2025, 6, 1), fetched_to, cache_dir)

    fill = pd.DataFrame({"time": list(pd.date_range("2025-06-03T05:00:00", "2025-06-03T07:00:00", freq="15min")),
                         "bid": [1.1] * 9, "ask": [1.1002] * 9})
    with patch("python_bridge.mt5_feed.fetch_ticks_range", return_value=fill):
        rep = tick_cache.repair_window_holes(symbol, datetime(2025, 6, 1),
                                             datetime(2025, 6, 5), cache_dir)
    assert rep["attempted"], "fallback window's hole should have been attempted"
    assert rep["healed"], f"hole should have healed via the covering window: {rep}"
    # the report/quality must describe the FILE's own bounds (sidecar exact
    # datetimes), not the date-level request
    assert rep["date_to"] == fetched_to.isoformat()


def test_is_holiday_closure_only_year_end_fx_shutdown():
    """Only Christmas/New-Year are genuine FX closures (no ticks, unfillable);
    FX TRADES THROUGH every other US holiday, so a gap there is a real defect,
    not a closure to skip (2026-07-25, AUDCHF decoy chased Dec closures; and
    the EURCHF-on-MLK real-missing-day lesson)."""
    assert tick_cache.is_holiday_closure("2023-12-22T23:54:00", 82.1)   # Christmas wknd
    assert tick_cache.is_holiday_closure("2024-12-31T19:59:00", 38.0)   # New Year
    assert not tick_cache.is_holiday_closure("2025-01-20T00:00:00", 24) # MLK Day - FX trades
    assert not tick_cache.is_holiday_closure("2025-02-17T00:00:00", 24) # Presidents - FX trades
    assert not tick_cache.is_holiday_closure("2024-11-01T00:00:00", 100)  # no holiday near
    # a month-scale hole near Christmas is a DEFECT, not a closure (too long)
    assert not tick_cache.is_holiday_closure("2024-12-24T00:00:00", 1400)


def test_auto_review_rejects_oversized_holiday_labeled_hole(tmp_path):
    """USDCAD burn 2026-07-29: the detector labels a gap by the nearest
    holiday to its START, so a 62-day data hole beginning near US
    Thanksgiving got tagged 'Thanksgiving' and the auto-review stamped it -
    USDCAD ran a WF fold missing four whole months. A holiday LABEL now
    only excuses a gap up to _MAX_HOLIDAY_HOURS; a longer one still fails."""
    import json
    from datetime import datetime
    from python_bridge import tick_cache as tc
    cache = str(tmp_path)
    F, T = datetime(2022, 6, 1), datetime(2023, 12, 22)
    path = tc._cache_path("USDCAD", F, T, cache)
    q = {"symbol": "USDCAD", "date_from": F.isoformat(), "date_to": T.isoformat(),
         "gaps": [{"start": "2022-10-31T23:55:24", "end": "2023-01-02T02:04:21",
                   "duration_hours": 1490.2, "holiday": "Thanksgiving"}],
         "bad_data_percent": 4.0}
    with open(tc._quality_path(path), "w", encoding="utf-8") as f:
        json.dump(q, f)
    # oversized holiday-labeled hole must NOT auto-stamp -> gate refuses
    try:
        tc.assert_data_verified("USDCAD", F, T, cache)
        raise AssertionError("gate accepted a 62-day 'holiday' hole!")
    except tc.UnverifiedDataError:
        pass
    # a genuine 82h Christmas closure DOES still auto-stamp
    q["gaps"] = [{"start": "2022-12-23T23:54:00", "end": "2022-12-27T09:54:00",
                  "duration_hours": 82.0, "holiday": "Christmas Day"}]
    with open(tc._quality_path(path), "w", encoding="utf-8") as f:
        json.dump(q, f)
    w = tc.assert_data_verified("USDCAD", F, T, cache)
    assert w is not None and w.get("verified")
