# -*- coding: utf-8 -*-
"""T-570 bundle: the tick tape of a live bot rotates by day, and what the driver wrote is read back whole by scripts/tape_files.py.

ticks.bin (the flight recorder, 24 bytes a tick) took every tick since the bot started and was never bounded: 0.83 GB for 14 bots, 41 MB a day, 15 GB a year. The patch makes ticks.bin hold ONE
day: a tick of a later day than the file's first tick moves the finished file to tape/ticks_YYYYMMDD[_N].bin (named by the day of its first tick) and starts a fresh ticks.bin; a batch that
crosses midnight is cut at it, so no tick is lost or written twice; a rotation that fails never stops the bot (the batch goes to the active file and the rotation is retried); the retention
(cfg.tape_retention_days, None = keep everything) removes the old days once an hour and never the newest two.

RED on the unpatched layer for the rotation, the split, the retry, the restart, the retention and the config key; GREEN by construction for what must not change: a batch of the same day is
appended to ticks.bin, every tick is recorded, a disk error freezes the bot as before.
"""
import inspect
import os
import re
import sys
from datetime import date

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

pytestmark = pytest.mark.guard

DAY = 86_400_000
D0 = (date(2026, 10, 7) - date(1970, 1, 1)).days            # the first day of the tests
NOW = 1_791_500_000.0


def _stamp(day_no):
    return date.fromordinal(date(1970, 1, 1).toordinal() + day_no).strftime("%Y%m%d")


def _driver(tmp_path, retention=None, now=NOW):
    from python_bridge.live.driver import LiveDriver
    from python_bridge.live.preflight import LiveConfig
    kw = {} if retention is None else {"tape_retention_days": retention}
    drv = LiveDriver.__new__(LiveDriver)
    drv.cfg = LiveConfig(symbol="EURCAD", magic=1, login=1, **kw)
    drv.alerts = []
    drv._alert = lambda level, msg: drv.alerts.append((level, msg))
    drv._freeze = lambda tag, msg: drv.alerts.append(("freeze:" + tag, msg))
    drv.clock_now = [now]
    drv._clock = lambda: drv.clock_now[0]
    drv.mono = [0.0]
    drv._monotonic = lambda: drv.mono[0]
    drv._ticks_path = str(tmp_path / "ticks.bin")
    return drv


def _batch(day_off, n, first_ms=0, step_ms=60_000):
    """n ticks of day D0 + day_off, `first_ms` after its midnight, `step_ms` apart (bid and ask encode the index, so a lost or doubled tick shows)."""
    base = (D0 + day_off) * DAY + first_ms
    msc = np.array([base + k * step_ms for k in range(n)], dtype=np.int64)
    bid = 1.1 + (day_off * 1000 + np.arange(n)) * 1e-6
    return msc, bid, bid + 0.0002


def _record(drv, *parts):
    msc = np.concatenate([p[0] for p in parts])
    bid = np.concatenate([p[1] for p in parts])
    ask = np.concatenate([p[2] for p in parts])
    drv._record_ticks(msc, bid, ask)
    return msc, bid, ask


def _read(path):
    return np.fromfile(path, dtype=[("msc", "<i8"), ("bid", "<f8"), ("ask", "<f8")])


def _tape_names(tmp_path):
    d = tmp_path / "tape"
    return sorted(os.listdir(d)) if d.is_dir() else []


# ------------------------------------------------------------------ what must not change (green by construction)
def test_a_batch_of_the_same_day_is_appended_to_ticks_bin_and_nothing_rotates(tmp_path):
    drv = _driver(tmp_path)
    a = _record(drv, _batch(0, 5))
    b = _record(drv, _batch(0, 5, first_ms=10 * 60_000))
    rec = _read(drv._ticks_path)
    assert len(rec) == 10 and list(rec["msc"]) == list(a[0]) + list(b[0])
    assert _tape_names(tmp_path) == [] and drv.alerts == []


def test_a_disk_error_on_the_append_still_freezes_the_bot(tmp_path, monkeypatch):
    drv = _driver(tmp_path)
    real_open = open

    def boom(path, mode="r", *a, **k):
        if str(path).endswith("ticks.bin") and "a" in mode:
            raise OSError(28, "No space left on device")
        return real_open(path, mode, *a, **k)
    monkeypatch.setattr("builtins.open", boom)
    drv._record_ticks(*_batch(0, 3))
    monkeypatch.undo()
    assert [lv for lv, _m in drv.alerts] == ["freeze:disk"] and "tick tape write failed" in drv.alerts[0][1]


# ------------------------------------------------------------------ the rotation
def test_the_first_tick_of_a_later_day_moves_the_finished_file_to_tape_and_starts_a_new_one(tmp_path):
    drv = _driver(tmp_path)
    a = _record(drv, _batch(0, 6, first_ms=20 * 3600_000))
    old_bytes = open(drv._ticks_path, "rb").read()
    b = _record(drv, _batch(1, 4, first_ms=60_000))
    assert _tape_names(tmp_path) == ["ticks_%s.bin" % _stamp(D0)]
    assert open(tmp_path / "tape" / ("ticks_%s.bin" % _stamp(D0)), "rb").read() == old_bytes
    rec = _read(drv._ticks_path)
    assert list(rec["msc"]) == list(b[0]) and len(rec) == 4
    assert drv.alerts == []


def test_a_batch_that_crosses_midnight_is_cut_at_it_and_no_tick_is_lost_or_doubled(tmp_path):
    drv = _driver(tmp_path)
    _record(drv, _batch(0, 3, first_ms=23 * 3600_000))
    crossing = _batch(0, 4, first_ms=23 * 3600_000 + 30 * 60_000, step_ms=20 * 60_000)         # 23:30, 23:50, 00:10 (next day), 00:30 (next day)
    assert int(crossing[0][1]) // DAY == D0 and int(crossing[0][3]) // DAY == D0 + 1
    _record(drv, crossing)
    day_file = _read(tmp_path / "tape" / ("ticks_%s.bin" % _stamp(D0)))
    active = _read(drv._ticks_path)
    assert len(day_file) == 5 and len(active) == 2
    assert all(int(m) // DAY == D0 for m in day_file["msc"]) and all(int(m) // DAY == D0 + 1 for m in active["msc"])
    joined = np.concatenate([day_file, active])
    assert list(joined["msc"][3:]) == list(crossing[0]) and list(joined["bid"][3:]) == list(crossing[1])


def test_a_batch_that_crosses_two_midnights_makes_two_day_files_named_by_their_first_day(tmp_path):
    drv = _driver(tmp_path)
    _record(drv, _batch(0, 2, first_ms=22 * 3600_000))
    long_gap = (np.array([(D0 + 1) * DAY + 5 * 3600_000, (D0 + 2) * DAY + 3_600_000, (D0 + 2) * DAY + 7_200_000], dtype=np.int64), np.array([1.2, 1.3, 1.4]), np.array([1.2002, 1.3002, 1.4002]))
    _record(drv, long_gap)
    assert _tape_names(tmp_path) == ["ticks_%s.bin" % _stamp(D0), "ticks_%s.bin" % _stamp(D0 + 1)]
    assert len(_read(tmp_path / "tape" / ("ticks_%s.bin" % _stamp(D0 + 1)))) == 1
    assert len(_read(drv._ticks_path)) == 2


def test_an_older_tick_inside_a_batch_does_not_rotate_backwards(tmp_path):
    drv = _driver(tmp_path)
    _record(drv, _batch(1, 3))
    msc, bid, ask = _batch(1, 3, first_ms=3_600_000)
    msc[1] = (D0 + 0) * DAY + 1000                                    # one tick of the PREVIOUS day, out of order
    drv._record_ticks(msc, bid, ask)
    assert _tape_names(tmp_path) == [] and len(_read(drv._ticks_path)) == 6


def test_a_restart_reads_the_day_of_the_active_file_from_its_head(tmp_path):
    first = _driver(tmp_path)
    _record(first, _batch(0, 5, first_ms=21 * 3600_000))
    second = _driver(tmp_path)                                        # a new process: nothing in memory
    assert second._tape_day is None
    _record(second, _batch(1, 3))
    assert _tape_names(tmp_path) == ["ticks_%s.bin" % _stamp(D0)] and len(_read(second._ticks_path)) == 3
    third = _driver(tmp_path)
    _record(third, _batch(1, 2, first_ms=3_600_000))                  # the same day again after another restart: no rotation
    assert _tape_names(tmp_path) == ["ticks_%s.bin" % _stamp(D0)] and len(_read(third._ticks_path)) == 5


def test_a_zeroed_head_is_skipped_to_the_first_valid_tick(tmp_path):
    zeros = np.zeros(3, dtype=[("msc", "<i8"), ("bid", "<f8"), ("ask", "<f8")])
    valid = np.array(list(zip(*_batch(0, 4))), dtype=zeros.dtype)
    with open(tmp_path / "ticks.bin", "wb") as f:
        f.write(zeros.tobytes() + valid.tobytes())
    drv = _driver(tmp_path)
    _record(drv, _batch(1, 2))
    assert _tape_names(tmp_path) == ["ticks_%s.bin" % _stamp(D0)], "a host break at the head of the file must not stop the rotation for good"


def test_a_name_that_is_taken_gets_a_sequence_number_and_an_archive_counts_as_taken(tmp_path):
    os.makedirs(tmp_path / "tape")
    open(tmp_path / "tape" / ("ticks_%s.bin" % _stamp(D0)), "wb").write(b"old")
    open(tmp_path / "tape" / ("ticks_%s_2.bin.gz" % _stamp(D0)), "wb").write(b"older")
    drv = _driver(tmp_path)
    _record(drv, _batch(0, 3))
    _record(drv, _batch(1, 2))
    assert _tape_names(tmp_path) == ["ticks_%s.bin" % _stamp(D0), "ticks_%s_2.bin.gz" % _stamp(D0), "ticks_%s_3.bin" % _stamp(D0)]
    assert open(tmp_path / "tape" / ("ticks_%s.bin" % _stamp(D0)), "rb").read() == b"old"


def test_a_crash_between_the_rename_and_the_first_write_leaves_a_readable_tape(tmp_path):
    import tape_files as TF
    drv = _driver(tmp_path)
    a = _record(drv, _batch(0, 4))
    os.makedirs(tmp_path / "tape")
    os.replace(drv._ticks_path, tmp_path / "tape" / ("ticks_%s.bin" % _stamp(D0)))          # the rename happened, the process died before the next write
    assert not os.path.exists(drv._ticks_path)
    after = _driver(tmp_path)
    b = _record(after, _batch(1, 3))
    rec = TF.records(str(tmp_path))
    assert list(rec["msc"]) == list(a[0]) + list(b[0])


def test_an_active_file_that_vanished_is_not_rotated_under_a_stale_day(tmp_path):
    """Someone moved or removed ticks.bin while the driver remembered its day: the next batch starts a new file under ITS day and nothing is renamed with the old one."""
    drv = _driver(tmp_path)
    _record(drv, _batch(0, 3))
    assert drv._tape_day == D0
    os.remove(drv._ticks_path)
    _record(drv, _batch(1, 2))
    assert _tape_names(tmp_path) == [] and len(_read(drv._ticks_path)) == 2 and drv._tape_day == D0 + 1
    _record(drv, _batch(1, 2, first_ms=3_600_000))
    assert _tape_names(tmp_path) == [] and len(_read(drv._ticks_path)) == 4


# ------------------------------------------------------------------ a rotation that fails never stops the bot
def test_a_failing_rotation_loses_nothing_alarms_once_and_is_retried_with_the_next_batch(tmp_path, monkeypatch):
    drv = _driver(tmp_path)
    a = _record(drv, _batch(0, 4))
    real = os.replace

    def locked(src, dst):
        raise PermissionError(13, "The process cannot access the file because it is being used by another process")
    monkeypatch.setattr(os, "replace", locked)
    b = _record(drv, _batch(1, 3))
    c = _record(drv, _batch(1, 2, first_ms=3_600_000))
    assert len(_read(drv._ticks_path)) == 9, "no tick may be lost while the rotation fails"
    warns = [m for lv, m in drv.alerts if lv == "warn"]
    assert len(warns) == 1 and "rotation failed" in warns[0], drv.alerts
    assert not any(lv.startswith("freeze") for lv, _m in drv.alerts), "a failed rotation must not freeze the bot"
    monkeypatch.setattr(os, "replace", real)
    d = _record(drv, _batch(1, 2, first_ms=7_200_000))
    # the active file held days 0 AND 1 when the rotation finally ran: it moves as one file named by its first day, the batch that triggered the retry starts the next
    assert _tape_names(tmp_path) == ["ticks_%s.bin" % _stamp(D0)]
    moved = _read(tmp_path / "tape" / ("ticks_%s.bin" % _stamp(D0)))
    assert list(moved["msc"]) == list(a[0]) + list(b[0]) + list(c[0])
    assert list(_read(drv._ticks_path)["msc"]) == list(d[0]), "the batch that triggered the successful retry starts the next active file"
    assert any(lv == "info" and "works again" in m for lv, m in drv.alerts), drv.alerts


# ------------------------------------------------------------------ what the driver wrote is read whole by the reader
def test_the_reader_reads_a_multi_day_stream_exactly_as_it_was_fed(tmp_path):
    import tape_files as TF
    drv = _driver(tmp_path)
    parts = [_batch(d, 5, first_ms=h * 3600_000) for d in range(4) for h in (1, 9, 17)]
    fed = [_record(drv, p) for p in parts]
    rec = TF.records(str(tmp_path))
    assert len(rec) == 60
    assert list(rec["msc"]) == [int(m) for f in fed for m in f[0]] and list(rec["bid"]) == [float(b) for f in fed for b in f[1]]
    assert len(TF.day_files(str(tmp_path))) == 3 and TF.tick_count(str(tmp_path)) == 60
    df, seams = TF.load_state(str(tmp_path))
    assert len(df) == 60 and seams == []


def test_the_names_the_driver_writes_are_the_names_the_reader_lists(tmp_path):
    import tape_files as TF
    drv = _driver(tmp_path)
    for d in range(3):
        _record(drv, _batch(d, 2))
    _record(drv, _batch(2, 2, first_ms=7_200_000))
    assert [os.path.basename(p) for p in TF.day_files(str(tmp_path))] == _tape_names(tmp_path)
    assert all(TF.is_day_name(n) for n in _tape_names(tmp_path))


# ------------------------------------------------------------------ the retention
def _make_days(tmp_path, ages_days, clock=NOW):
    os.makedirs(tmp_path / "tape", exist_ok=True)
    names = []
    for i, age in enumerate(ages_days):
        n = "ticks_%s.bin" % _stamp(D0 - 100 + i)
        p = tmp_path / "tape" / n
        p.write_bytes(b"x" * 24)
        os.utime(p, (clock - age * 86400.0, clock - age * 86400.0))
        names.append(n)
    return names


def test_retention_none_keeps_everything(tmp_path):
    drv = _driver(tmp_path)
    names = _make_days(tmp_path, [400, 300, 200, 100])
    drv._tape_housekeeping()
    assert _tape_names(tmp_path) == sorted(names)


def test_retention_removes_the_days_older_than_the_limit_and_never_the_newest_two(tmp_path):
    drv = _driver(tmp_path, retention=7)
    names = _make_days(tmp_path, [30, 20, 10, 6, 5, 1])
    drv._tape_housekeeping()
    assert _tape_names(tmp_path) == sorted(names[3:]), "the 30, 20 and 10 day old files go, 6, 5 and 1 stay"
    assert any(lv == "info" and "3 finished day file" in m for lv, m in drv.alerts)
    drv2 = _driver(tmp_path / "other", retention=1)
    (tmp_path / "other").mkdir()
    names2 = _make_days(tmp_path / "other", [90, 80, 70])
    drv2._tape_housekeeping()
    assert _tape_names(tmp_path / "other") == sorted(names2[1:]), "after a long stop the newest two stay however old they are"


def test_retention_leaves_half_written_files_and_strangers_alone(tmp_path):
    drv = _driver(tmp_path, retention=1)
    names = _make_days(tmp_path, [50, 40, 30, 20])
    for stranger in ("ticks_20200101.bin.tmp", "ticks_20200101.bin.gz.part", "notes.txt"):
        p = tmp_path / "tape" / stranger
        p.write_bytes(b"x")
        os.utime(p, (NOW - 999 * 86400.0, NOW - 999 * 86400.0))
    drv._tape_housekeeping()
    left = _tape_names(tmp_path)
    assert {"ticks_20200101.bin.tmp", "ticks_20200101.bin.gz.part", "notes.txt"} <= set(left)
    assert [n for n in left if re.match(r"^ticks_\d{8}\.bin$", n)] == sorted(names[2:])


def test_retention_runs_at_most_once_an_hour(tmp_path):
    drv = _driver(tmp_path, retention=7)
    _make_days(tmp_path, [30, 20, 10, 9, 8])
    drv._tape_housekeeping()
    assert len(_tape_names(tmp_path)) == 2, "the first pass removes the three old files and keeps the newest two"
    p = tmp_path / "tape" / "ticks_20200101.bin"
    p.write_bytes(b"x" * 24)
    os.utime(p, (NOW - 500 * 86400.0, NOW - 500 * 86400.0))
    drv.mono[0] = 1800.0
    drv._tape_housekeeping()
    assert p.exists(), "a second pass within the hour must do nothing"
    drv.mono[0] = 3601.0
    drv._tape_housekeeping()
    assert not p.exists() and len(_tape_names(tmp_path)) == 2


def test_retention_survives_a_file_that_cannot_be_removed(tmp_path, monkeypatch):
    drv = _driver(tmp_path, retention=1)
    names = _make_days(tmp_path, [50, 40, 30, 20])
    monkeypatch.setattr(os, "remove", lambda p: (_ for _ in ()).throw(PermissionError(13, "in use")))
    drv._tape_housekeeping()                                          # must not raise
    monkeypatch.undo()
    assert _tape_names(tmp_path) == sorted(names)


def test_retention_without_a_tape_folder_is_a_no_op(tmp_path):
    drv = _driver(tmp_path, retention=7)
    drv._tape_housekeeping()
    assert drv.alerts == []


# ------------------------------------------------------------------ the config and the wiring
def test_the_default_keeps_everything_and_the_launcher_passes_the_key():
    from python_bridge.live.preflight import LiveConfig
    assert LiveConfig(symbol="EURCAD", magic=1, login=1).tape_retention_days is None
    assert LiveConfig(symbol="EURCAD", magic=1, login=1, tape_retention_days=7).tape_retention_days == 7
    src = open(os.path.join(ROOT, "scripts", "live_bot_demo.py"), encoding="utf-8").read()
    assert 'tape_retention_days=cfg.get("tape_retention_days")' in src


def test_the_loop_calls_the_housekeeping_after_both_branches():
    from python_bridge.live.driver import LiveDriver
    src = inspect.getsource(LiveDriver._loop_once)
    assert src.rstrip().endswith("self._tape_housekeeping()"), src[-200:]
