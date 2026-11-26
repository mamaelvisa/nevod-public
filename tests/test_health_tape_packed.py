# -*- coding: utf-8 -*-
"""T-570: the health sweep notices a tape packer that stopped running - and says nothing on a machine that never adopted it.

scripts/tape_pack.py packs the finished days of a bot's tape to .gz and logs each applied run to logs/tape_pack.jsonl. health_sweep.check_tape_packed reads that log: no log, no business; a last run
older than three days with plain finished days older than that lying around is a dead schedule; a last run with problems is reported.
"""
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import health_sweep as H  # noqa: E402

NOW = dt.datetime(2026, 10, 12, 12, 0, 0).timestamp()


def _log(tmp_path, rows):
    p = tmp_path / "tape_pack.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return str(p)


def _run(days_ago, errors=()):
    at = dt.datetime.fromtimestamp(NOW - days_ago * 86400.0).strftime("%Y-%m-%dT%H:%M:%S")
    return {"at": at, "apply": True, "dirs": 14, "files": 3, "bytes_before": 1000, "bytes_after": 170, "errors": list(errors)}


def _bot(tmp_path, name="bot_state_robo_eurusd", plain_ages=(), packed_ages=()):
    d = tmp_path / "live" / name / "tape"
    d.mkdir(parents=True, exist_ok=True)
    for i, age in enumerate(plain_ages):
        p = d / ("ticks_202610%02d.bin" % (1 + i))
        p.write_bytes(b"x" * 24)
        os.utime(p, (NOW - age * 86400.0, NOW - age * 86400.0))
    for i, age in enumerate(packed_ages):
        p = d / ("ticks_202609%02d.bin.gz" % (1 + i))
        p.write_bytes(b"x")
        os.utime(p, (NOW - age * 86400.0, NOW - age * 86400.0))
    return str(tmp_path / "live")


def test_a_machine_that_never_ran_the_packer_hears_nothing(tmp_path):
    live = _bot(tmp_path, plain_ages=(30, 20, 10))
    assert H.check_tape_packed(str(tmp_path / "nope.jsonl"), live, now=NOW) == []


def test_an_empty_or_unreadable_log_is_not_a_problem(tmp_path):
    live = _bot(tmp_path, plain_ages=(30,))
    p = tmp_path / "tape_pack.jsonl"
    p.write_text("", encoding="utf-8")
    assert H.check_tape_packed(str(p), live, now=NOW) == []
    p.write_text("not json\n{broken\n", encoding="utf-8")
    assert H.check_tape_packed(str(p), live, now=NOW) == []


def test_a_recent_run_with_old_plain_days_is_fine(tmp_path):
    live = _bot(tmp_path, plain_ages=(30, 20))
    assert H.check_tape_packed(_log(tmp_path, [_run(1.0)]), live, now=NOW) == []


def test_a_dead_schedule_with_plain_days_older_than_the_limit_is_reported(tmp_path):
    live = _bot(tmp_path, plain_ages=(30, 20, 1))
    probs = H.check_tape_packed(_log(tmp_path, [_run(5.0)]), live, now=NOW)
    assert [p.key for p in probs] == ["tape_unpacked"]
    assert "5 СУТ" in probs[0].text and "2" in probs[0].text and "T-570" in probs[0].text
    assert H.severity_of("tape_unpacked") == "warn"


def test_a_dead_schedule_with_nothing_to_pack_is_not_a_problem(tmp_path):
    live = _bot(tmp_path, plain_ages=(1, 2), packed_ages=(30, 20))
    assert H.check_tape_packed(_log(tmp_path, [_run(9.0)]), live, now=NOW) == []


def test_the_last_run_that_reported_problems_is_reported(tmp_path):
    live = _bot(tmp_path)
    probs = H.check_tape_packed(_log(tmp_path, [_run(2.0), _run(0.5, errors=[{"file": "x", "action": "kept_original"}])]), live, now=NOW)
    assert [p.key for p in probs] == ["tape_pack_errors"] and "1 ПРОБЛЕМ" in probs[0].text


def test_only_the_last_line_counts(tmp_path):
    live = _bot(tmp_path, plain_ages=(30,))
    rows = [_run(8.0, errors=[{"file": "x"}]), _run(0.2)]
    assert H.check_tape_packed(_log(tmp_path, rows), live, now=NOW) == []


def test_the_check_is_in_the_sweep_list():
    src = open(os.path.join(os.path.dirname(HERE), "scripts", "health_sweep.py"), encoding="utf-8").read()
    assert '("лента упакована", check_tape_packed)' in src
