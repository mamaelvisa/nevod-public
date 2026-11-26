import subprocess
from datetime import datetime
from unittest.mock import patch

import pytest

from python_bridge.remote.ssh_jobs import _scp_with_retry, build_remote_job

_TEST_KEY = "/home/test/.ssh/testkey"


def test_build_remote_job_scps_config_and_builds_ssh_command():
    with patch("python_bridge.remote.ssh_jobs.subprocess.run") as mock_run:
        job = build_remote_job(
            job_id="abc123",
            remote_host="user@192.0.2.40",
            remote_repo_path="/home/user/setka",
            remote_python="python3",
            local_config_path="/tmp/abc123.json",
            remote_config_path="/home/user/setka/scratch/abc123.json",
            symbol="EURUSD",
            date_from=datetime(2025, 1, 1),
            date_to=datetime(2025, 6, 1),
            identity_file=_TEST_KEY,
        )

    mock_run.assert_called_once_with(
        ["scp", "-i", _TEST_KEY, "-o", "BatchMode=yes", "-o", "ConnectTimeout=45",
         "-o", "StrictHostKeyChecking=accept-new",
         "/tmp/abc123.json", "user@192.0.2.40:/home/user/setka/scratch/abc123.json"],
        check=True, capture_output=True, text=True,
    )
    assert job.job_id == "abc123"
    assert job.command[0] == "ssh"
    assert "-i" in job.command and _TEST_KEY in job.command
    assert "BatchMode=yes" in job.command
    assert job.command[-2] == "user@192.0.2.40"
    remote_command = job.command[-1]
    assert "python_bridge.remote.remote_worker" in remote_command
    assert "EURUSD 2025-01-01 2025-06-01" in remote_command
    assert "--cache-dir /home/user/setka/tick_cache" in remote_command


def test_build_remote_job_respects_explicit_cache_dir():
    with patch("python_bridge.remote.ssh_jobs.subprocess.run"):
        job = build_remote_job(
            job_id="x", remote_host="user@host", remote_repo_path="/opt/setka",
            remote_python="python3.12", local_config_path="/tmp/x.json",
            remote_config_path="/opt/setka/x.json", symbol="EURUSD",
            date_from=datetime(2025, 1, 1), date_to=datetime(2025, 2, 1),
            remote_cache_dir="/mnt/data/tick_cache", identity_file=_TEST_KEY,
        )
    remote_command = job.command[-1]
    assert "--cache-dir /mnt/data/tick_cache" in remote_command
    assert "python3.12" in remote_command


def test_build_remote_job_with_empty_identity_file_omits_dash_i():
    with patch("python_bridge.remote.ssh_jobs.subprocess.run"):
        job = build_remote_job(
            job_id="x", remote_host="user@host", remote_repo_path="/opt/setka",
            remote_python="python3", local_config_path="/tmp/x.json",
            remote_config_path="/opt/setka/x.json", symbol="EURUSD",
            date_from=datetime(2025, 1, 1), date_to=datetime(2025, 2, 1),
            identity_file="",
        )
    assert "-i" not in job.command


def test_scp_with_retry_succeeds_after_transient_failure():
    """Mirrors what was actually observed against the real server: an
    occasional "Connection closed" on the first attempt, succeeding on a
    retry - MaxStartups throttling, not a real fault."""
    call_count = 0

    def _side_effect(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise subprocess.CalledProcessError(255, args[0], stderr="Connection closed")
        return None

    with patch("python_bridge.remote.ssh_jobs.subprocess.run", side_effect=_side_effect), \
         patch("python_bridge.remote.ssh_jobs.time.sleep"):
        _scp_with_retry("/tmp/x.json", "host:/tmp/x.json", _TEST_KEY, attempts=3, delay=0)

    assert call_count == 2


def test_scp_with_retry_raises_after_exhausting_attempts():
    with patch("python_bridge.remote.ssh_jobs.subprocess.run",
               side_effect=subprocess.CalledProcessError(255, ["scp"], stderr="nope")), \
         patch("python_bridge.remote.ssh_jobs.time.sleep"):
        with pytest.raises(RuntimeError, match="failed after 3 attempts"):
            _scp_with_retry("/tmp/x.json", "host:/tmp/x.json", _TEST_KEY, attempts=3, delay=0)
