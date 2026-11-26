# -*- coding: utf-8 -*-
"""T-283 and T-285: the two fields a card must carry honestly.

Both defects are of one class the constitution names by hand: a number that
is not what it is called. T-283 - `peak_memory_mb` on Linux was the rss at
the moment of the report, not a peak, and the farm's admission gate was
calibrated on it. T-285 - the spread pad rides in as a CONFIG field and never
reached the card, so the 11.09 incident (14 765 cards computed with
spread_pad_pips = 0 while the campaign was believed padded) is invisible
after the fact.

These are unit tests on purpose: both live inside run_one_trial, and a test
that has to run a trial would never be run.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.loadtest.supervisor_worker import peak_memory_bytes   # noqa: E402

# guard: приборный тест, гоняется на КАЖДОМ коммите (scripts/test_sweep.py --fast)
pytestmark = pytest.mark.guard


class _Win(object):
    """psutil.Process().memory_info() as Windows presents it."""
    peak_wset = 900 * 1024 * 1024
    rss = 100 * 1024 * 1024


class _Linux(object):
    """...and as Linux presents it: no peak_wset at all."""
    rss = 100 * 1024 * 1024


def test_windows_still_uses_peak_wset():
    """The fix must not move a single Windows number - only the wrong one."""
    assert peak_memory_bytes(_Win()) == _Win.peak_wset


def test_linux_peak_is_not_the_rss_of_this_moment():
    """THE WHOLE POINT: on Linux the answer comes from the kernel high-water
    mark, so it is at least the live rss and normally well above it - a field
    named "peak" that equals the momentary rss is the defect, not the fix."""
    if not hasattr(os, "getrusage") and "resource" not in sys.modules:
        try:
            import resource                                    # noqa: F401
        except ImportError:
            pytest.skip("resource module absent - not a POSIX box")
    got = peak_memory_bytes(_Linux())
    assert got >= _Linux.rss, got
    import resource
    maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if maxrss and maxrss * 1024 > _Linux.rss:
        # the interpreter running the tests has itself touched more than the
        # 100 MB of the fake reading, so the answer MUST come from the kernel
        assert got == maxrss * 1024, (got, maxrss)
        assert got != _Linux.rss, "peak equals the momentary rss - T-283 is back"


def test_missing_everything_never_returns_none():
    """A card field is not allowed to become None because a platform was odd."""
    class Bare(object):
        rss = 7
    assert peak_memory_bytes(Bare()) >= 7


def test_card_payload_carries_the_spread_pad():
    """T-285: the pad is a field of the CONFIG, and the card must repeat it.

    Checked at the source line rather than through a trial: the payload takes
    it off cfg, so a config carrying 1.7 must put 1.7 on the card, and a
    config with no pad at all must put an explicit zero (NOT a missing key -
    "no pad" and "pad unknown" are different answers, and the incident was
    exactly the first being read as impossible)."""
    from python_bridge.config import SupervisorConfig
    assert "spread_pad_pips" in SupervisorConfig.__dataclass_fields__
    cfg = SupervisorConfig(symbol="EURCAD", spread_pad_pips=1.7)
    assert float(getattr(cfg, "spread_pad_pips", 0.0) or 0.0) == 1.7
    bare = SupervisorConfig(symbol="EURCAD")
    assert float(getattr(bare, "spread_pad_pips", 0.0) or 0.0) == 0.0

    src = open(os.path.join(ROOT, "python_bridge", "loadtest",
                            "supervisor_worker.py"), encoding="utf-8").read()
    head, _, tail = src.partition('"tick_cache_sha256": tick_cache_sha256,')
    assert tail, "payload больше не строится вокруг tick_cache_sha256"
    assert '"spread_pad_pips"' in tail.split("}")[0], \
        "spread_pad_pips ушёл из payload - карточка снова не помнит спред (T-285)"
