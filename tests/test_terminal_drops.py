"""T-619 (26.10): health_sweep's caller of scripts/terminal_drops.py wraps the counter's tuples into Problems."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import health_sweep as hs  # noqa: E402
import terminal_drops as td  # noqa: E402


def test_check_wraps_tuples_into_problems(monkeypatch):
    monkeypatch.setattr(td, "problems", lambda now=None: [("terminal_drops:MT5Live", "text", "voice")])
    found = hs.check_terminal_drops()
    assert [(p.key, p.text, p.voice) for p in found] == [("terminal_drops:MT5Live", "text", "voice")]


def test_check_is_quiet_when_the_counter_is_quiet(monkeypatch):
    monkeypatch.setattr(td, "problems", lambda now=None: [])
    assert hs.check_terminal_drops() == []


def test_the_sweep_runs_the_check():
    src = open(os.path.join(ROOT, "scripts", "health_sweep.py"), encoding="utf-8").read()
    assert '("обрывы связи терминалов", check_terminal_drops)' in src
