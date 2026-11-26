# -*- coding: utf-8 -*-
"""T-570: scripts/tape_files.py - the tape as a LIST of files reads exactly like the tape as ONE file.

The hazard is silent: a reader that opens ticks.bin alone after the day rotation reads one day and says nothing. These tests pin the contract the readers rely on: the same frame as
python_bridge.live.tape.load on the concatenated file, seams over the whole list, a torn tail named by its file, the .bin winning over its own archive, the order of the day files.
"""
import gzip
import os
import struct
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import tape_files as TF                                       # noqa: E402
from python_bridge.live.tape import TapeCorrupt, load as tape_load, scan as tape_scan   # noqa: E402

DAY = 86_400_000
T0 = 1_791_000_000_000


def _pack(rows):
    return b"".join(struct.pack("<qdd", m, b, a) for m, b, a in rows)


def _ticks(day, n=6, step=60_000):
    base = T0 + day * DAY
    return [(base + k * step, 1.1000 + day * 1e-3 + k * 1e-5, 1.1001 + day * 1e-3 + k * 1e-5) for k in range(n)]


def _write(path, rows, gz=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    raw = _pack(rows)
    if gz:
        with gzip.open(path, "wb") as f:
            f.write(raw)
    else:
        with open(path, "wb") as f:
            f.write(raw)


def _layout(tmp_path, days=3, gz_days=()):
    """days finished days under tape/ (day 0..days-1) and the active ticks.bin with day `days`."""
    sd = str(tmp_path)
    for d in range(days):
        name = "ticks_%s.bin" % ("202610%02d" % (7 + d))
        _write(os.path.join(sd, "tape", name + (".gz" if d in gz_days else "")), _ticks(d), gz=d in gz_days)
    _write(os.path.join(sd, "ticks.bin"), _ticks(days))
    return sd


def _single_file(tmp_path, days=3):
    sd = os.path.join(str(tmp_path), "single")
    rows = [r for d in range(days + 1) for r in _ticks(d)]
    _write(os.path.join(sd, "ticks.bin"), rows)
    return sd


def test_a_state_dir_with_only_ticks_bin_reads_exactly_like_the_old_loader(tmp_path):
    sd = str(tmp_path)
    _write(os.path.join(sd, "ticks.bin"), _ticks(0, 9))
    df_new, seams_new = TF.load_state(sd)
    df_old, seams_old = tape_load(os.path.join(sd, "ticks.bin"))
    assert df_new.equals(df_old) and seams_new == seams_old == []
    rec_new, sm_new, tail_new = TF.scan_state(sd)
    rec_old, sm_old, tail_old = tape_scan(os.path.join(sd, "ticks.bin"))
    assert np.array_equal(rec_new, rec_old) and sm_new == sm_old and tail_new == tail_old == 0


def test_day_files_plus_the_active_file_read_as_one_continuous_tape(tmp_path):
    rotated = _layout(tmp_path / "r", days=3)
    single = _single_file(tmp_path / "s", days=3)
    df_r, _ = TF.load_state(rotated)
    df_s, _ = TF.load_state(single)
    assert len(df_r) == 24 and df_r.equals(df_s)
    assert TF.tick_count(rotated) == 24


def test_packed_days_read_like_plain_ones(tmp_path):
    plain = _layout(tmp_path / "p", days=3)
    packed = _layout(tmp_path / "g", days=3, gz_days=(0, 2))
    df_p, _ = TF.load_state(plain)
    df_g, _ = TF.load_state(packed)
    assert df_p.equals(df_g)
    assert TF.tick_count(packed) == 24
    assert TF.uncompressed_size(os.path.join(packed, "tape", "ticks_20261007.bin.gz")) == 6 * 24
    assert TF.tape_bytes(packed) == sum(os.path.getsize(p) for p in TF.files(packed))


def test_the_order_is_by_day_then_by_sequence_and_strangers_are_ignored(tmp_path):
    sd = str(tmp_path)
    for n in ("ticks_20261008.bin", "ticks_20261007_2.bin", "ticks_20261007.bin", "ticks_20261007_10.bin"):
        _write(os.path.join(sd, "tape", n), _ticks(0, 1))
    for stranger in ("ticks_2026.bin", "ticks_20261007.txt", "ticks_20261007.bin.tmp", "notes.bin", "ticks_20261007.bin.gz.part"):
        with open(os.path.join(sd, "tape", stranger), "wb") as f:
            f.write(b"x")
    names = [os.path.basename(p) for p in TF.day_files(sd)]
    assert names == ["ticks_20261007.bin", "ticks_20261007_2.bin", "ticks_20261007_10.bin", "ticks_20261008.bin"]


def test_a_bin_and_its_own_archive_count_once_and_the_bin_wins(tmp_path):
    sd = str(tmp_path)
    _write(os.path.join(sd, "tape", "ticks_20261007.bin"), _ticks(0, 4))
    _write(os.path.join(sd, "tape", "ticks_20261007.bin.gz"), _ticks(0, 4), gz=True)
    _write(os.path.join(sd, "ticks.bin"), _ticks(1, 3))
    assert [os.path.basename(p) for p in TF.day_files(sd)] == ["ticks_20261007.bin"]
    assert TF.tick_count(sd) == 7


def test_a_seam_in_a_day_file_is_found_with_a_global_index_and_refuses_by_default(tmp_path):
    sd = str(tmp_path)
    rows0 = _ticks(0, 4) + [(0, 0.0, 0.0), (0, 0.0, 0.0)]
    _write(os.path.join(sd, "tape", "ticks_20261007.bin"), rows0)
    _write(os.path.join(sd, "ticks.bin"), _ticks(1, 3))
    with pytest.raises(TapeCorrupt) as e:
        TF.load_state(sd)
    assert "2 zero records" in str(e.value)
    df, seams = TF.load_state(sd, allow_seams=True)
    assert len(df) == 7 and len(seams) == 1 and seams[0].start == 4 and seams[0].count == 2
    # the gap is measured ACROSS the file boundary: the live neighbours are the last tick of the day file and the first of the active one
    assert seams[0].gap_sec == pytest.approx(((T0 + 1 * DAY) - (T0 + 3 * 60_000)) / 1000.0)


def test_a_seam_at_a_file_edge_is_one_seam_not_two(tmp_path):
    sd = str(tmp_path)
    _write(os.path.join(sd, "tape", "ticks_20261007.bin"), _ticks(0, 3) + [(0, 0.0, 0.0)])
    _write(os.path.join(sd, "ticks.bin"), [(0, 0.0, 0.0)] + _ticks(1, 3))
    _rec, seams, _tail = TF.scan_state(sd)
    assert len(seams) == 1 and seams[0].count == 2


def test_a_torn_tail_in_a_finished_day_refuses_and_names_the_file(tmp_path):
    sd = _layout(tmp_path, days=2)
    with open(os.path.join(sd, "tape", "ticks_20261008.bin"), "ab") as f:
        f.write(b"\x01\x02\x03")
    with pytest.raises(TapeCorrupt) as e:
        TF.load_state(sd)
    assert "ticks_20261008.bin" in str(e.value) and "3 bytes" in str(e.value)
    # the meter reports it without refusing
    _rec, _seams, tail = TF.scan_state(sd)
    assert tail == 3


def test_no_tape_is_an_error_not_an_empty_frame(tmp_path):
    with pytest.raises(FileNotFoundError):
        TF.load_state(str(tmp_path))
    assert TF.files(str(tmp_path)) == [] and TF.tape_bytes(str(tmp_path)) == 0 and TF.tick_count(str(tmp_path)) == 0


def test_out_of_order_records_across_a_boundary_are_sorted_like_inside_one_file(tmp_path):
    sd = str(tmp_path)
    _write(os.path.join(sd, "tape", "ticks_20261007.bin"), [(3000, 1.1002, 1.1003), (1000, 1.1000, 1.1001)])
    _write(os.path.join(sd, "ticks.bin"), [(2000, 1.1001, 1.1002)])
    df, _ = TF.load_state(sd)
    assert list(df["time"].astype("int64") // 10 ** 6) == [1000, 2000, 3000]


def test_records_returns_the_raw_list_in_file_order(tmp_path):
    sd = _layout(tmp_path, days=2)
    rec = TF.records(sd)
    assert len(rec) == 18 and int(rec["msc"][0]) == T0 and int(rec["msc"][-1]) == T0 + 2 * DAY + 5 * 60_000


def test_state_dir_of_only_recognises_the_active_tape_name(tmp_path):
    assert TF.state_dir_of(os.path.join(str(tmp_path), "ticks.bin")) == str(tmp_path)
    assert TF.state_dir_of(os.path.join(str(tmp_path), "fixture_tape.bin")) is None
