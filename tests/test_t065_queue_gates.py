# -*- coding: utf-8 -*-
"""T-065: ворота Т41 стоят в САМИХ узких горлах python_bridge.

Патч A: QueueStore.add - тикет попадает в очередь пятью дорогами, и все
пять теперь проходят ворота (CLI-дорога несёт расписку args["launch_gates"]
и не проверяется повторно). Патч B1: причина обхода из args тикета едет в
argv кампании. Патч B2: main() оптимизатора сам стоит за скрин-воротами.

Тесты монтируют check_ticket, а не настоящий скрин-стор: здесь проверяется
ПРОВОДКА (кто кого зовёт и что переживает дорогу), решение о пороге - у
launch_gates и его собственных тестов.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.manager import launch_gates as G
from python_bridge.manager import queue_store as QS
from python_bridge.manager import task_types

pytestmark = pytest.mark.guard


def _verdict(kind, gate=None, message="проба", detail=None):
    ok = kind in (G.OK, G.ACK)
    return G.GateVerdict(gate=gate or G.SCREEN_GATE, ok=ok, kind=kind,
                         message=message, detail=dict(detail or {}))


def _mk_store(tmp_path):
    return QS.QueueStore(str(tmp_path / "queue"))


def _campaign_args():
    return {"symbol": "XAUUSD", "date_from": "2025-01-01",
            "date_to": "2025-06-01", "n_trials": 5,
            "catalog_dir": "run_catalog/T065_PROBE"}


def test_add_refuses_blocking_verdict_under_enforce(tmp_path, monkeypatch):
    monkeypatch.setenv("NEVOD_GATES", "enforce")
    v = _verdict(G.REFUSE)
    assert v.blocks
    monkeypatch.setattr(G, "check_ticket", lambda *a, **k: [v])
    q = _mk_store(tmp_path)
    with pytest.raises(QS.GateRefused):
        q.add("campaign", _campaign_args())
    assert q.list() == [], "отвергнутый тикет не должен попасть в очередь"


def test_add_passes_with_written_reason_and_reason_reaches_argv(tmp_path, monkeypatch):
    monkeypatch.setenv("NEVOD_GATES", "enforce")
    seen = {}

    def fake_check(ticket_type, args, **kw):
        seen.update(kw)
        return [_verdict(G.ACK, message="ОБХОД: причина принята")]

    monkeypatch.setattr(G, "check_ticket", fake_check)
    q = _mk_store(tmp_path)
    args = dict(_campaign_args(), skip_screen="T065: приёмочная проба")
    t = q.add("campaign", args)
    # причина дошла до ворот приёмки...
    assert seen.get("skip_screen") == "T065: приёмочная проба"
    # ...осталась в тикете вместе с распиской...
    assert t.args.get("skip_screen") == "T065: приёмочная проба"
    assert "launch_gates" in t.args
    # ...и ДОЖИВАЕТ до пуска: argv кампании несёт --skip-screen (патч B1)
    argv = task_types._campaign(t.args)
    i = argv.index("--skip-screen")
    assert argv[i + 1] == "T065: приёмочная проба"


def test_add_skips_gates_when_cli_already_gated(tmp_path, monkeypatch):
    monkeypatch.setenv("NEVOD_GATES", "enforce")
    calls = []
    monkeypatch.setattr(G, "check_ticket",
                        lambda *a, **k: calls.append(1) or [_verdict(G.REFUSE)])
    q = _mk_store(tmp_path)
    args = dict(_campaign_args(), launch_gates={"mode": "enforce"})
    t = q.add("campaign", args)          # расписка CLI -> без повторных ворот
    assert calls == [] and t.id


def test_add_is_fail_open_when_gates_break(tmp_path, monkeypatch):
    monkeypatch.setenv("NEVOD_GATES", "enforce")

    def boom(*a, **k):
        raise RuntimeError("ворота сломаны")

    monkeypatch.setattr(G, "check_ticket", boom)
    q = _mk_store(tmp_path)
    t = q.add("campaign", _campaign_args())
    assert t.id, "сломанные ворота не имеют права ронять постановку"


def test_non_campaign_tickets_are_never_gated(tmp_path, monkeypatch):
    monkeypatch.setenv("NEVOD_GATES", "enforce")
    calls = []
    monkeypatch.setattr(G, "check_ticket",
                        lambda *a, **k: calls.append(1) or [])
    q = _mk_store(tmp_path)
    t = q.add("bench", {"anything": 1})
    assert calls == [] and t.id


def test_check_screen_only_carries_no_floor_gate(monkeypatch):
    """Патч B2 сознательно НЕ зовёт ворота пола: их ack принимается на
    приёмке и в argv не переезжает - повторная кара отвергала бы законно
    принятый тикет. Красный здесь = кто-то расширил пусковые ворота."""
    monkeypatch.setattr(G, "load_verdict", lambda *a, **k: None)
    out = G.check_screen_only("EURUSD")
    assert all(v.gate == G.SCREEN_GATE for v in out), out


def test_optimizer_parser_accepts_skip_screen():
    from python_bridge.optimize_supervisor_config_fast import _build_parser
    args = _build_parser().parse_args(
        ["EURUSD", "2025-01-01", "2025-02-01", "--n-trials", "1",
         "--skip-screen", "проба"])
    assert args.skip_screen == "проба"
