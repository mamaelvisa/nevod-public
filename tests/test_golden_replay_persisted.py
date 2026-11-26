# -*- coding: utf-8 -*-
"""T-112: голден-реплей §7 через ЖУРНАЛ НА ДИСКЕ, а не только в памяти.

Контракт LIVE_CORE_CONTRACT §7 называет голден-реплей детерминизменными
воротами живой ветки. Механизм существовал с самого начала и был доказан на
симуляции (tests/test_live_engine.py), но до 19.08.2026 боевой запуск его НЕ
ВЗВОДИЛ, а сам журнал жил только в списке в памяти - то есть у живой сессии
записи не оставалось, и ворота ни разу не стояли.

Здесь проверяется то, чего раньше не было: журнал, ЗАПИСАННЫЙ НА ДИСК и
прочитанный обратно, воспроизводит сессию, и подмена одной строки ФАЙЛА ломает
воспроизведение. Ворота, которые нельзя завалить, воротами не являются.
"""

import json

import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.live.broker_port import (JournalingPort, JournalWriter,
                                            ReplayBroker, ReplayError,
                                            SimBroker, load_journal,
                                            split_journal)
from python_bridge.live.engine_live import LiveTickGridEngine
from python_bridge.live.sim_harness import run_live_sim

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-01 00:00:00")


def _tape(rows):
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=i), b, a) for i, (b, a) in enumerate(rows)],
        columns=["time", "bid", "ask"])


def _engine(port, **over):
    base = dict(lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
                multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
                max_lot=0.0, mult_stop=0, max_open_orders=10,
                vol_candle_max_size=0, max_spread=50, gap_control="no_gap")
    base.update(over)
    return LiveTickGridEngine(
        port, EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT,
        is_buy=True, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))


SCENE = _tape([(1.1000, 1.1001), (1.0980, 1.0981), (1.0960, 1.0961),
               (1.1010, 1.1011), (1.1060, 1.1061)])


def _record(path):
    """Сессия под SimBroker с журналом, ПИШУЩИМСЯ НА ДИСК."""
    writer = JournalWriter(str(path))
    broker = SimBroker()
    port = JournalingPort(broker, sink=writer)
    eng = _engine(port)
    cycles = run_live_sim(eng, broker, SCENE)
    return eng, cycles, port


def test_journal_reaches_disk_and_matches_memory(tmp_path):
    """Главное, чего не было: журнал переживает процесс."""
    p = tmp_path / "journal.jsonl"
    _, _, port = _record(p)
    assert port.journal, "сессия не записала ни одного вызова"
    on_disk = load_journal(str(p))
    assert on_disk == port.journal


def test_replay_from_the_FILE_reproduces_the_session(tmp_path):
    p = tmp_path / "journal.jsonl"
    eng1, cycles1, _ = _record(p)

    calls, _inj = split_journal(load_journal(str(p)))
    replay_port = ReplayBroker(calls)
    eng2 = _engine(replay_port)
    from python_bridge.live.sim_harness import run_live_replay
    cycles2 = run_live_replay(eng2, SCENE, {})
    replay_port.assert_exhausted()

    assert len(cycles2) == len(cycles1)
    assert eng2.realized_total == eng1.realized_total
    assert [(o.lvl, o.open_price, o.lot) for o in eng2.orders] \
        == [(o.lvl, o.open_price, o.lot) for o in eng1.orders]


def test_tampering_ONE_LINE_of_the_file_breaks_replay(tmp_path):
    """Приёмка T-112 дословно: подмена одной записи журнала обязана ронять
    воспроизведение. Иначе ворота не ворота."""
    p = tmp_path / "journal.jsonl"
    _record(p)

    lines = p.read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) >= 2, "сцена дала слишком короткий журнал"
    first = json.loads(lines[0])
    first["method"] = "close_position"          # подменяем ВЫЗОВ
    lines[0] = json.dumps(first, ensure_ascii=False)
    p.write_text("\n".join(lines), encoding="utf-8")

    calls, _ = split_journal(load_journal(str(p)))
    from python_bridge.live.sim_harness import run_live_replay
    with pytest.raises(ReplayError):
        run_live_replay(_engine(ReplayBroker(calls)), SCENE, {})


def test_dropping_a_line_breaks_replay(tmp_path):
    """Второй способ испортить: не подменить, а потерять запись."""
    p = tmp_path / "journal.jsonl"
    _record(p)
    lines = p.read_text(encoding="utf-8").strip().split("\n")
    p.write_text("\n".join(lines[1:]), encoding="utf-8")

    calls, _ = split_journal(load_journal(str(p)))
    from python_bridge.live.sim_harness import run_live_replay
    with pytest.raises(ReplayError):
        run_live_replay(_engine(ReplayBroker(calls)), SCENE, {})


def test_injections_are_recorded_alongside_calls():
    """Записи инъекций отделимы от вызовов брокера: ReplayBroker ест только
    вызовы, а факты рынка идут другим путём. Без разделения журнал не
    скормить."""
    j = [{"method": "market_open", "args": {}, "result": None},
         {"method": "inject_pending_fills", "args": {"n": 1}, "result": None},
         {"method": "close_position", "args": {}, "result": None}]
    calls, inj = split_journal(j)
    assert [r["method"] for r in calls] == ["market_open", "close_position"]
    assert [r["method"] for r in inj] == ["inject_pending_fills"]


# --------------------------------------------------------------- T-117 ---

def test_journaling_port_passes_the_driver_surface_through():
    """Драйвер берёт у брокера девять членов помимо ордерных вызовов.

    T-112 поставил JournalingPort на БОЕВОЙ путь, а обёртка знала только шесть
    ордерных методов - значит живой запуск падал с AttributeError. Поймано
    первым же сухим предполётом 20.08 (T-117). Тест перечисляет ровно то, что
    трогает driver.py, чтобы следующая обёртка не отвалилась молча.
    """
    from python_bridge.live.broker_port import JournalingPort

    class _Fake:
        frozen_reasons = {"x": "y"}
        frozen = True
        wal = "wal-obj"
        stats = {"n": 1}

        def freeze(self, tag, msg):
            return ("froze", tag, msg)

        def unfreeze(self, tag):
            return ("unfroze", tag)

        def snapshot(self):
            return "snap"

        def account(self):
            return "acc"

        def history_since(self, t):
            return ["deal"]

        def _resolve_in_flight(self):
            return "resolved"

    port = JournalingPort(_Fake())
    assert port.frozen_reasons == {"x": "y"}
    assert port.frozen is True
    assert port.wal == "wal-obj"
    assert port.stats == {"n": 1}
    assert port.freeze("t", "m") == ("froze", "t", "m")
    assert port.unfreeze("t") == ("unfroze", "t")
    assert port.snapshot() == "snap"
    assert port.account() == "acc"
    assert port.history_since(0) == ["deal"]
    assert port._resolve_in_flight() == "resolved"
    # НИЧЕГО ИЗ ЭТОГО НЕ ПОПАДАЕТ В ЖУРНАЛ: журнал про вызовы, меняющие книгу.
    assert port.journal == []


def test_journaling_port_refuses_an_unknown_name_loudly():
    """Сквозная делегация пустила бы БУДУЩИЙ вызов брокера мимо журнала.

    Это и есть причина, по которой список явный: молчаливый проброс разъехал
    бы голден-реплей ровно там, где его считают доказанным.
    """
    from python_bridge.live.broker_port import JournalingPort

    class _Fake:
        def some_new_broker_call(self):            # noqa: D401
            return "unjournalled"

    port = JournalingPort(_Fake())
    with pytest.raises(AttributeError) as e:
        port.some_new_broker_call()
    assert "не пробрасывает" in str(e.value)
    assert "_PASSTHROUGH" in str(e.value)
