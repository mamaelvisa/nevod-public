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
    return f"CS\t0\t{hhmmss}\tTester\t{text}"


def test_scan_finds_init_failure_after_dispatch(tmp_path, monkeypatch):
    since = time.time() - 5  # comfortably before the log line below
    later = datetime.now().strftime("%H:%M:%S") + ".500"
    _write_agent_log(tmp_path, [
        _line(later, "Инициализация была неудачной для советника Experts\\release5.ex5"),
    ])
    monkeypatch.setattr(osc, "_AGENT_LOG_GLOB", str(tmp_path / "Agent-*" / "logs" / "*.log"))
    hit = osc._scan_agent_log_for_init_failure(since)
    assert hit is not None
    assert "неудачной для советника" in hit


def test_scan_ignores_failure_line_before_dispatch(tmp_path, monkeypatch):
    # a stale failure line from an EARLIER pass today must not false-positive
    # a later, genuinely successful (or genuinely flat) pass
    _write_agent_log(tmp_path, [
        _line("00:00:01.000", "Инициализация была неудачной для советника Experts\\release5.ex5"),
    ])
    monkeypatch.setattr(osc, "_AGENT_LOG_GLOB", str(tmp_path / "Agent-*" / "logs" / "*.log"))
    since = time.time()  # now, well after the 00:00:01 line
    hit = osc._scan_agent_log_for_init_failure(since)
    assert hit is None


def test_scan_returns_none_with_no_matching_log(tmp_path, monkeypatch):
    monkeypatch.setattr(osc, "_AGENT_LOG_GLOB", str(tmp_path / "Agent-*" / "logs" / "*.log"))
    assert osc._scan_agent_log_for_init_failure(time.time()) is None


def test_scan_returns_none_when_no_failure_needle_present(tmp_path, monkeypatch):
    since = time.time()
    later = datetime.now().strftime("%H:%M:%S") + ".500"
    _write_agent_log(tmp_path, [
        _line(later, "USDCAD,H1: 2189963 ticks, 518 bars generated."),
    ])
    monkeypatch.setattr(osc, "_AGENT_LOG_GLOB", str(tmp_path / "Agent-*" / "logs" / "*.log"))
    assert osc._scan_agent_log_for_init_failure(since) is None
