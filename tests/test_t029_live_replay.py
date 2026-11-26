# -*- coding: utf-8 -*-
"""T-029: тесты сверки живого бота с движком.

Стерегут ДВЕ вещи. Первая - что инструмент не лжёт на битой ленте: нулевые
дыры (след аварийного перезапуска, две такие есть в записанной сессии) обязаны
быть посчитаны и выброшены, а не скормлены движку ценой ноль. Вторая - что
проверка сдвига времени УМЕЕТ ПРОВАЛИТЬСЯ: лента в серверном времени, WAL в
unix, и без сдвига операции промахиваются мимо ленты на сотни пунктов. Прибор,
неспособный дать отрицательный ответ, не доказывает ничего.

Живая улика (`docs/live/experiment_2026-08-02_EURUSD/`) проверяется отдельным
тестом и помечена как медленная: 175 198 тиков читаются с диска.
"""

import json
import os
import struct

import pytest

from scripts.t029_live_replay import (load_tape, load_wal, verify_offset)

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "docs", "live", "experiment_2026-08-02_EURUSD")


def _write_tape(path, rows):
    """rows: (msc, bid, ask) - тот же формат, что пишет LiveDriver._record_ticks."""
    with open(path, "wb") as f:
        for msc, bid, ask in rows:
            f.write(struct.pack("<qdd", msc, bid, ask))


def test_zero_holes_are_counted_and_dropped(tmp_path):
    """Нулевая запись - это дыра, которой файл дополнен после потерянной
    записи. Прочитанная как есть, она даёт движку цену НОЛЬ."""
    p = tmp_path / "ticks.bin"
    _write_tape(p, [(1000, 1.1000, 1.1001),
                    (0, 0.0, 0.0),          # дыра
                    (0, 0.0, 0.0),          # и вторая, как в записанной сессии
                    (2000, 1.1002, 1.1003)])
    tape, health = load_tape(str(p))
    assert health["total"] == 4
    assert health["dropped"] == 2
    assert health["kept"] == 2
    assert (tape["bid"] > 0).all() and (tape["ask"] > 0).all()


def test_out_of_order_ticks_are_sorted_not_silently_kept(tmp_path):
    p = tmp_path / "ticks.bin"
    _write_tape(p, [(3000, 1.1002, 1.1003),
                    (1000, 1.1000, 1.1001),
                    (2000, 1.1001, 1.1002)])
    tape, health = load_tape(str(p))
    assert health["dropped"] == 0
    assert list(tape["time"].astype("int64") // 10**6) == [1000, 2000, 3000]


def test_wal_keeps_only_filled_and_pairs_intent_with_result(tmp_path):
    p = tmp_path / "wal.jsonl"
    rows = [
        {"t": "intent", "cid": "a", "ts": 10.0, "op": "market_open",
         "is_buy": True, "lot": 0.01, "price": 1.1},
        {"t": "result", "cid": "a", "status": "filled", "price": 1.10005, "lot": 0.01},
        {"t": "intent", "cid": "b", "ts": 20.0, "op": "market_open",
         "is_buy": False, "lot": 0.01, "price": 1.2},
        {"t": "result", "cid": "b", "status": "refused", "retcode": 10016},
        {"t": "intent", "cid": "c", "ts": 5.0, "op": "close_position",
         "is_buy": False, "lot": 0.02, "price": 1.3},
        {"t": "result", "cid": "c", "status": "filled", "price": 1.30001, "lot": 0.02},
    ]
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    wal = load_wal(str(p))
    assert [r["cid"] for r in wal] == ["c", "a"]     # отсортировано по времени
    assert all(r["price"] for r in wal)
    assert "b" not in [r["cid"] for r in wal]        # отказ не решение об исполнении


def test_offset_check_can_fail(tmp_path):
    """Отрицательный двойник: при НЕВЕРНОМ сдвиге согласие цен обязано
    рассыпаться. Без этого проверка сдвига подтверждала бы что угодно."""
    p = tmp_path / "ticks.bin"
    base = 1_000_000_000_000
    hour = 3_600_000
    rows = [(base + k * 60_000, 1.1000 + k * 1e-5, 1.1001 + k * 1e-5)
            for k in range(240)]
    _write_tape(p, rows)
    tape, _ = load_tape(str(p))
    # операция, записанная в unix-время, лента - в серверном (+1 час)
    wal = [{"op": "market_open", "is_buy": False, "lot": 0.01,
            "price": 1.1000 + 60 * 1e-5, "ts": (base + 60 * 60_000) / 1000.0 - 3600}]
    good = verify_offset(tape, wal, 1)
    bad = verify_offset(tape, wal, 0)
    assert good["median_pts"] < 1.0
    assert bad["median_pts"] > 10.0, "проверка сдвига не умеет провалиться"


@pytest.mark.skipif(not os.path.exists(os.path.join(FIXTURE, "ticks.bin")),
                    reason="улика живой сессии не найдена")
def test_recorded_session_is_readable_and_carries_its_known_flaws():
    """Записанная сессия 02-06.08.2026, как она закоммичена. Числа здесь -
    те, на которых стоит вывод T-029; если они поедут, вывод пересуживается."""
    tape, health = load_tape(os.path.join(FIXTURE, "ticks.bin"))
    assert health["total"] == 175198
    assert health["dropped"] == 2          # две нулевые дыры, найдены 19.08
    wal = load_wal(os.path.join(FIXTURE, "wal.jsonl"))
    assert len(wal) == 12
    assert sum(1 for r in wal if r["op"] == "market_open") == 8
    assert sum(1 for r in wal if r["op"] == "close_position") == 4
    off = verify_offset(tape, wal, 3)
    assert off["median_pts"] <= 5.0        # серверное время GMT+3 подтверждено
    off0 = verify_offset(tape, wal, 0)
    assert off0["median_pts"] > off["median_pts"]
