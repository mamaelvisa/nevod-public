"""'See OOS' (2026-07-25): the Tester runs Model=4 (every tick on real ticks)
but silently substitutes SYNTHETIC ticks where real ones are missing, saying so
only in the agent log. _scan_agent_log_for_tick_gaps must surface those spans so
a pass result never hides a fabricated window quarter. Real sample (EURJPY,
2025.02.03-07, 02.05 had no ticks)."""
import time
from datetime import datetime

from python_bridge import optimize_supervisor_config as osc


def _write_agent_log(tmp_path, lines: list[str]):
    log_dir = tmp_path / "Agent-127.0.0.1-3000" / "logs"
    log_dir.mkdir(parents=True)
    path = log_dir / (datetime.now().strftime("%Y%m%d") + ".log")
    path.write_text("\n".join(lines), encoding="utf-16")
    return path


def _line(hhmmss: str, text: str) -> str:
    return f"CS\t0\t{hhmmss}\tCore 01\t{text}"


_EURJPY_GAP = [
    "EURJPY : 2025.02.05 23:59 - no real ticks within a day",
    "EURJPY : real ticks begin from 2025.02.03 00:00:00",
    ("EURJPY : 2025.02.03 00:00 - 2025.02.07 00:00  real ticks absent for 1431 "
     "minutes of 5723 total minute bars, every tick generation used"),
    "EURJPY : 2025.02.03 00:00 - 2025.02.07 00:00  real ticks absent for 1 whole days",
]


def test_detects_whole_day_gap_and_flags_not_ok(tmp_path, monkeypatch):
    since = time.time() - 5
    later = datetime.now().strftime("%H:%M:%S") + ".829"
    _write_agent_log(tmp_path, [_line(later, m) for m in _EURJPY_GAP])
    monkeypatch.setattr(osc, "_AGENT_LOG_GLOB", str(tmp_path / "Agent-*" / "logs" / "*.log"))

    cov = osc._scan_agent_log_for_tick_gaps(since, symbol="EURJPY")
    assert cov is not None
    assert cov["absent_minutes"] == 1431
    assert cov["total_minutes"] == 5723
    assert cov["absent_whole_days"] == 1
    assert cov["real_ticks_begin"] == "2025.02.03 00:00:00"
    assert cov["window"] == "2025.02.03 00:00 - 2025.02.07 00:00"
    assert cov["no_tick_days"] == ["2025.02.05"]
    assert 0.24 < cov["absent_fraction"] < 0.26
    assert cov["ok"] is False  # a whole missing day -> flagged blind/OOS


def test_full_coverage_returns_none(tmp_path, monkeypatch):
    since = time.time() - 5
    later = datetime.now().strftime("%H:%M:%S") + ".500"
    _write_agent_log(tmp_path, [
        _line(later, "EURJPY,H1: 2189963 ticks, 518 bars generated."),
    ])
    monkeypatch.setattr(osc, "_AGENT_LOG_GLOB", str(tmp_path / "Agent-*" / "logs" / "*.log"))
    assert osc._scan_agent_log_for_tick_gaps(since, symbol="EURJPY") is None


def test_small_fraction_no_whole_day_is_ok(tmp_path, monkeypatch):
    # a tiny synthetic patch (below the floor, no whole day) is surfaced but ok=True
    since = time.time() - 5
    later = datetime.now().strftime("%H:%M:%S") + ".100"
    _write_agent_log(tmp_path, [
        _line(later, ("GBPUSD : 2025.03.03 00:00 - 2025.03.07 00:00  real ticks absent "
                      "for 3 minutes of 5723 total minute bars, every tick generation used")),
    ])
    monkeypatch.setattr(osc, "_AGENT_LOG_GLOB", str(tmp_path / "Agent-*" / "logs" / "*.log"))
    cov = osc._scan_agent_log_for_tick_gaps(since, symbol="GBPUSD")
    assert cov is not None
    assert cov["absent_whole_days"] == 0
    assert cov["ok"] is True


def test_ignores_lines_before_dispatch(tmp_path, monkeypatch):
    # a gap logged by an EARLIER pass today must not attach to a later pass
    _write_agent_log(tmp_path, [_line("00:00:01.000", m) for m in _EURJPY_GAP])
    monkeypatch.setattr(osc, "_AGENT_LOG_GLOB", str(tmp_path / "Agent-*" / "logs" / "*.log"))
    assert osc._scan_agent_log_for_tick_gaps(time.time(), symbol="EURJPY") is None


def test_symbol_filter_excludes_other_symbols(tmp_path, monkeypatch):
    since = time.time() - 5
    later = datetime.now().strftime("%H:%M:%S") + ".829"
    _write_agent_log(tmp_path, [_line(later, m) for m in _EURJPY_GAP])
    monkeypatch.setattr(osc, "_AGENT_LOG_GLOB", str(tmp_path / "Agent-*" / "logs" / "*.log"))
    # a pass on a different symbol must not pick up EURJPY's gap
    assert osc._scan_agent_log_for_tick_gaps(since, symbol="AUDUSD") is None


def test_no_symbol_filter_aggregates(tmp_path, monkeypatch):
    since = time.time() - 5
    later = datetime.now().strftime("%H:%M:%S") + ".829"
    _write_agent_log(tmp_path, [_line(later, m) for m in _EURJPY_GAP])
    monkeypatch.setattr(osc, "_AGENT_LOG_GLOB", str(tmp_path / "Agent-*" / "logs" / "*.log"))
    cov = osc._scan_agent_log_for_tick_gaps(since)  # symbol=None
    assert cov is not None and cov["absent_whole_days"] == 1
