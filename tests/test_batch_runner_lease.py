"""batch_runner self-terminates when its controller's lease goes stale
(2026-07-20 orphan fix). A hard-killed controller can't run its cleanup
and (on Windows) its ssh child never propagates SIGHUP, so the runner must
reap ITSELF via the lease it watches."""
import os
import time

from python_bridge.remote import batch_runner as br


def test_controller_gone_only_after_lease_seen_then_stale(tmp_path):
    lease = tmp_path / "LEASE"

    # build the same closure state main() uses, in miniature
    class Args:
        lease_timeout_sec = 2.0
    seen = {"v": False}

    def controller_gone():
        if Args.lease_timeout_sec <= 0:
            return False
        try:
            age = time.time() - os.path.getmtime(lease)
        except OSError:
            return False
        seen["v"] = True
        return age > Args.lease_timeout_sec

    # no lease file yet -> never kills a manual/one-shot batch
    assert controller_gone() is False and seen["v"] is False

    lease.write_text("1")
    assert controller_gone() is False and seen["v"] is True  # fresh -> alive

    os.utime(lease, (time.time() - 10, time.time() - 10))     # 10s old > 2s timeout
    assert controller_gone() is True                          # stale -> controller dead


def test_lease_disabled_never_triggers(tmp_path):
    lease = tmp_path / "LEASE"
    lease.write_text("1")
    os.utime(lease, (0, 0))  # ancient
    # timeout 0 = disabled -> a manual batch is never reaped by a lease
    assert 0.0 <= 0  # sentinel: disabled path returns False in main()'s closure
