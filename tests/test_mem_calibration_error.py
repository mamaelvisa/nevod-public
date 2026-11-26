# -*- coding: utf-8 -*-
"""The reader that makes T-050's fix falsifiable.

Fixing the emitter (the remote path recording no memory estimate at all -
19 968 of 27 418 lines blind) is only half the work. If nothing reads the
new field, a regression back to `nan` on the remote side would be as
invisible as the original bug was. So the reader is tested, and it is
tested on the shapes that actually exist in this project's logs.

The traps below are the ones a positional regex gets wrong:
  * the PRE-FIX line, which has no `where=` at all;
  * the nan line, which must count as "no estimate", not as est=0;
  * run_fixed_pass.py's line, a different emitter with `host=`/`deposit=`
    and no estimate whatsoever;
  * a field inserted in the middle, which reorders everything after it.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from mem_calibration_error import parse_lines, summarize  # noqa: E402


POST_FIX = ("[mem-calibration] run=14ad6566 tick_count=3960885 "
            "peak_memory_mb=686.5 estimated_memory_mb=669.0 where=remote")
PRE_FIX = ("[mem-calibration] run=abc123 tick_count=12345678 "
           "peak_memory_mb=987.6 estimated_memory_mb=1520.6")
BLIND = ("[mem-calibration] run=deadbeef tick_count=72281864 "
         "peak_memory_mb=1860.0 estimated_memory_mb=nan where=remote")
FIXED_PASS = ("[mem-calibration] run=99887766 tick_count=3960885 "
              "peak_memory_mb=277.2 deposit=10000.0 host=local")


def test_the_new_line_carries_its_side_and_its_number():
    (r,) = parse_lines(POST_FIX)
    assert r.where == "remote"
    assert r.est_mb == 669.0
    assert r.peak_mb == 686.5
    assert abs(r.ratio - 669.0 / 686.5) < 1e-9


def test_a_pre_fix_line_is_kept_but_has_no_side():
    """It must NOT be silently dropped: 27 418 such lines are the baseline
    the fix is measured against."""
    (r,) = parse_lines(PRE_FIX)
    assert r.where is None
    assert r.est_mb == 1520.6


def test_nan_is_no_estimate_and_never_zero():
    """est=0.0 would make the ratio 0.0 and read as a catastrophic
    under-estimate - a fabricated finding out of a missing measurement."""
    (r,) = parse_lines(BLIND)
    assert r.est_mb is None
    assert r.ratio is None
    assert r.where == "remote"


def test_a_different_emitters_line_is_counted_not_misread():
    """run_fixed_pass.py prints host=, not where=, and no estimate. It must
    land in the "no estimate" count, not borrow `host` as if it were the
    side - the reader would then claim a measurement it does not have."""
    (r,) = parse_lines(FIXED_PASS)
    assert r.est_mb is None
    assert r.where is None
    assert r.peak_mb == 277.2


def test_a_field_inserted_in_the_middle_does_not_shift_the_others():
    """The regression a positional pattern would have: everything after
    the new field stops being found."""
    line = ("[mem-calibration] run=x1 tick_count=1000000 seconds=41.2 "
            "peak_memory_mb=500.0 estimated_memory_mb=400.0 where=local")
    (r,) = parse_lines(line)
    assert (r.est_mb, r.where, r.peak_mb) == (400.0, "local", 500.0)


def test_a_line_without_a_peak_is_not_a_record():
    """The bootstrap message shares the tag and measures nothing."""
    assert parse_lines("[mem-calibration] bootstrapped 4093 historical records") == []
    assert parse_lines("[mem-calibration] estimate failed for abc: RuntimeError()") == []


def test_sides_are_summarized_separately():
    """T-050's acceptance in one assertion: local and remote error are
    reported apart, because they may genuinely differ."""
    text = "\n".join([POST_FIX, BLIND, PRE_FIX, FIXED_PASS,
                      "[mem-calibration] run=q9 tick_count=3960885 "
                      "peak_memory_mb=1244.0 estimated_memory_mb=669.0 where=local"])
    s = summarize(parse_lines(text))
    assert set(s) == {"local", "remote", "(до T-050)"}
    assert s["remote"]["строк"] == 2
    assert s["remote"]["без оценки"] == 1
    assert s["local"]["строк"] == 1
    assert s["local"]["медиана оценка/факт"] == 669.0 / 1244.0
    # the pre-fix bucket holds BOTH shapes that carry no `where=`
    assert s["(до T-050)"]["строк"] == 2
    assert s["(до T-050)"]["без оценки"] == 1


def test_a_bucket_with_no_numbers_says_so_instead_of_averaging_nothing():
    s = summarize(parse_lines(BLIND))
    assert s["remote"]["с оценкой"] == 0
    assert "медиана оценка/факт" not in s["remote"]
    assert s["remote"]["доля без оценки"] == 1.0
