# -*- coding: utf-8 -*-
"""T-447: the sweep speaks when the janitor cannot restore the cards disk floor.

The janitor wrote "ПОЛ НЕ ВОССТАНОВЛЕН" for host "cards" 529 times over nine days and the
verdict never left logs/disk_janitor.jsonl. health_sweep.check_cards_disk reads it.
"""
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import health_sweep as H  # noqa: E402

BAD = "ПОЛ НЕ ВОССТАНОВЛЕН"
OK = "уборка не нужна"


def _log(tmp_path, rows):
    p = tmp_path / "disk_janitor.jsonl"
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return str(p)


def _row(host, ts, verdict, free=17.4):
    return {"ts": ts.strftime("%Y-%m-%dT%H:%M:%S"), "host": host, "free_before": free,
            "floor": 30.0, "verdict": verdict}


def test_speaks_after_an_hour_of_unrestored_floor(tmp_path):
    t0 = dt.datetime(2026, 9, 27, 10, 0, 0)
    rows = [_row("cards", t0, OK)] + [_row("cards", t0 + dt.timedelta(minutes=15 * k), BAD)
                                      for k in range(1, 13)]
    now = (t0 + dt.timedelta(hours=3, minutes=5)).timestamp()
    probs = H.check_cards_disk(_log(tmp_path, rows), now=now)
    assert len(probs) == 1 and probs[0].key == "cards_disk"
    assert "3 Ч" in probs[0].text and "T-447" in probs[0].voice


def test_silent_when_the_floor_is_back(tmp_path):
    t0 = dt.datetime(2026, 9, 27, 10, 0, 0)
    rows = [_row("cards", t0, BAD), _row("cards", t0 + dt.timedelta(hours=5), OK, free=45.0)]
    assert H.check_cards_disk(_log(tmp_path, rows), now=(t0 + dt.timedelta(hours=6)).timestamp()) == []


def test_silent_for_a_short_dip(tmp_path):
    t0 = dt.datetime(2026, 9, 27, 10, 0, 0)
    rows = [_row("cards", t0, OK), _row("cards", t0 + dt.timedelta(minutes=15), BAD)]
    now = (t0 + dt.timedelta(minutes=45)).timestamp()
    assert H.check_cards_disk(_log(tmp_path, rows), now=now) == []


def test_other_hosts_do_not_count(tmp_path):
    t0 = dt.datetime(2026, 9, 27, 10, 0, 0)
    rows = [_row("farm", t0 + dt.timedelta(minutes=15 * k), BAD) for k in range(12)]
    rows.append(_row("cards", t0 + dt.timedelta(hours=3), OK))
    assert H.check_cards_disk(_log(tmp_path, rows), now=(t0 + dt.timedelta(hours=4)).timestamp()) == []


def test_missing_log_is_not_an_alarm(tmp_path):
    assert H.check_cards_disk(str(tmp_path / "nope.jsonl")) == []
