# -*- coding: utf-8 -*-
"""T-597: the sweep reads the SMART counter of the system SSD itself and speaks when the passport is near.

Until 17.10.2026 the counter was read only by the briefing at the start of a session, the log stood at 12.10 for five days and the briefing priced the rate from the old points: '0.5 TB/day, 85 days' while the disk was
written at 1.2 TB a day. health_sweep.check_disk_wear keeps the log and speaks; the arithmetic lives in disk_wear.wear_state (its own self-test).
"""
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import health_sweep as H  # noqa: E402

D = "Apacer AS350_256GB"
NOW = dt.datetime(2026, 10, 17, 12, 0, 0)


def _log(tmp_path, points, disk=D):
    """points = [(timedelta before NOW, terabytes)]"""
    p = tmp_path / "disk_wear.jsonl"
    p.write_text("".join(json.dumps({"t": (NOW - d).isoformat(timespec="seconds"), "disks": {disk: tb}}) + "\n" for d, tb in points), encoding="utf-8")
    return str(p)


def _ack(tmp_path, until, reason="the operator knows"):
    p = tmp_path / "disk_wear_ack.json"
    p.write_text(json.dumps({"until": until, "reason": reason}), encoding="utf-8")
    return str(p)


def _no_read():
    raise AssertionError("the SMART counter must not be read while the log is fresh")


def _check(tmp_path, points, ack=None, rows_fn=_no_read, now=NOW, disk=D):
    return H.check_disk_wear(_log(tmp_path, points, disk), ack or str(tmp_path / "no_ack.json"), now=now.timestamp(), rows_fn=rows_fn)


H1 = dt.timedelta(hours=1)
D1 = dt.timedelta(days=1)
D2 = dt.timedelta(days=2)


def test_speaks_when_the_passport_is_near(tmp_path):
    # 1.2 TB in 23 h = 1.252 TB/day against 2.2 TB in 1.96 days = 1.123: the larger rate, 44.8 TB left = 35.8 days
    probs = _check(tmp_path, [(D2, 133.0), (D1, 134.0), (H1, 135.2)])
    assert len(probs) == 1 and probs[0].key == "disk_wear"
    assert "ИЗНОС ДИСКА Apacer AS350_256GB" in probs[0].text and "через 36 сут" in probs[0].text and "(22.11)" in probs[0].text
    assert "1.25 ТБ в сутки" in probs[0].text and "T-597" in probs[0].text and "T-597" in probs[0].voice


def test_the_critical_key_under_two_weeks(tmp_path):
    probs = _check(tmp_path, [(D2, 150.0), (H1, 160.0)])
    assert [p.key for p in probs] == ["disk_wear:crit"]
    assert H.severity_of("disk_wear:crit") == "crit" and H.severity_of("disk_wear") == "warn" and H.severity_of("disk_wear_blind") == "warn"


def test_silent_when_the_passport_is_far(tmp_path):
    assert _check(tmp_path, [(D2, 100.0), (H1, 100.6)]) == []


def test_the_boundary_of_sixty_days_is_silent(tmp_path):
    # 60 TB left at exactly 1 TB a day = exactly 60 days: not nearer than 60
    assert _check(tmp_path, [(D1, 119.0), (dt.timedelta(0), 120.0)]) == []
    assert len(_check(tmp_path, [(D1, 118.9), (dt.timedelta(0), 120.0)])) == 1


def test_one_record_is_no_verdict(tmp_path):
    assert _check(tmp_path, [(H1, 170.0)]) == []


def test_a_disk_without_a_passport_is_ignored(tmp_path):
    assert _check(tmp_path, [(D2, 10.0), (H1, 1000.0)], disk="WDC WD2500AAKX-083CA") == []


def test_the_ack_silences_the_alarm_until_its_date(tmp_path):
    pts = [(D2, 133.0), (D1, 134.0), (H1, 135.2)]
    assert _check(tmp_path, pts, ack=_ack(tmp_path, "2026-10-20")) == []
    assert _check(tmp_path, pts, ack=_ack(tmp_path, "2026-10-17")) == []                 # the day itself still counts
    assert len(_check(tmp_path, pts, ack=_ack(tmp_path, "2026-10-16"))) == 1             # expired
    bad = tmp_path / "bad_ack.json"
    bad.write_text("{not json", encoding="utf-8")
    assert len(_check(tmp_path, pts, ack=str(bad))) == 1                                 # a broken ack never silences
    odd = tmp_path / "odd_ack.json"
    odd.write_text(json.dumps({"until": 5}), encoding="utf-8")
    assert len(_check(tmp_path, pts, ack=str(odd))) == 1


def test_a_log_that_is_a_day_old_and_unreadable_is_a_problem_the_ack_does_not_silence(tmp_path):
    def broken():
        raise OSError("WMI молчит")
    probs = _check(tmp_path, [(dt.timedelta(hours=30), 130.0)], ack=_ack(tmp_path, "2026-12-31"), rows_fn=broken)
    assert [p.key for p in probs] == ["disk_wear_blind"] and "2026-10-16T06:00:00" in probs[0].text
    probs = H.check_disk_wear(str(tmp_path / "none.jsonl"), str(tmp_path / "none.json"), now=NOW.timestamp(), rows_fn=broken)
    assert [p.key for p in probs] == ["disk_wear_blind"] and "нет" in probs[0].text


def test_a_failed_read_with_a_fresh_enough_log_is_not_yet_an_alarm(tmp_path):
    def broken():
        raise OSError("WMI молчит")
    assert _check(tmp_path, [(dt.timedelta(hours=7), 100.0)], rows_fn=broken) == []      # due for a read, the read failed, the log is 7 h old: wait


def test_reads_and_appends_only_when_due(tmp_path):
    calls = []

    def rows():
        calls.append(1)
        return [{"name": D, "tb": 135.0}, {"name": "hdd", "tb": None}]
    log = tmp_path / "disk_wear.jsonl"
    ack = str(tmp_path / "no_ack.json")
    assert H.check_disk_wear(str(log), ack, now=NOW.timestamp(), rows_fn=rows) == []                                    # the first record: no rate yet
    assert len(calls) == 1 and len(log.read_text(encoding="utf-8").splitlines()) == 1
    assert json.loads(log.read_text(encoding="utf-8").splitlines()[0])["disks"] == {D: 135.0}
    H.check_disk_wear(str(log), ack, now=(NOW + dt.timedelta(hours=5)).timestamp(), rows_fn=rows)
    assert len(calls) == 1                                                                                               # not due within six hours
    H.check_disk_wear(str(log), ack, now=(NOW + dt.timedelta(hours=7)).timestamp(), rows_fn=rows)
    assert len(calls) == 2 and len(log.read_text(encoding="utf-8").splitlines()) == 2


def test_the_new_record_counts_in_the_same_pass(tmp_path):
    # the log stands 30 h back at 130 TB, the read gives 150 TB: 20 TB in 1.25 days = 16 TB a day, 1.9 days left
    log = _log(tmp_path, [(dt.timedelta(hours=30), 130.0)])
    probs = H.check_disk_wear(log, str(tmp_path / "no_ack.json"), now=NOW.timestamp(), rows_fn=lambda: [{"name": D, "tb": 150.0}])
    assert [p.key for p in probs] == ["disk_wear:crit"] and "через 2 сут" in probs[0].text
