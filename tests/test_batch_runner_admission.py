"""batch_runner memory admission (2026-07-19 swap-thrash incident): reserve
each worker's FULL estimate against TOTAL ram, not live-available, so a
year job that grows 300MB->3.3GB over its life can't be over-admitted into
swap thrash (30 workers landed on 46GB and hung the box SSH-unreachable)."""

from python_bridge.remote.batch_runner import memory_worker_cap


def test_farmnode_year_job_cap_is_safe_not_thrashing():
    # deployed config (2026-07-19): 48GB box, calib peak 3363MB x 1.1 margin
    # = 3699MB/worker, fraction 0.85 -> 11 workers (raised from the initial
    # conservative 8 after the real Linux peak matched calib and left 21GB
    # idle). Real use 11 x 3.3GB = ~36GB of 48, ~12GB genuinely free.
    cap = memory_worker_cap(total_mb=48119, per_worker_mb=3699, fraction=0.85)
    assert cap == 11
    # real per-worker peak is ~3363MB; actual usage leaves >6GB for OS+cache
    assert 48119 - cap * 3363 > 6000
    # the initial post-incident conservative setting was 8 - still safe, and
    # NOTHING near the 30 that thrashed the box
    assert memory_worker_cap(48119, 4372, 0.80) == 8


def test_scales_with_ram_and_shrinks_with_worker_size():
    assert memory_worker_cap(96000, 4372) == 17   # +48GB ~ doubles workers
    assert memory_worker_cap(46000, 700) > memory_worker_cap(46000, 4372)  # light short trials -> many
    assert memory_worker_cap(8000, 4372) >= 1      # never starves to 0


def test_update_mem_estimate_converges_to_observed_worst_both_ways():
    from python_bridge.remote.batch_runner import update_mem_estimate
    # UP from an optimistic prior (the 900MB-vs-6GB OOM storm)
    est, worst = update_mem_estimate(900.0, 6090.0, worst_seen_mb=0.0)
    assert est == 6090.0 * 1.15 and worst == 6090.0
    # DOWN from a pessimistic prior (the 6-slots-on-120-cores underload):
    # the prior is just a prior - real observations replace it
    est, worst = update_mem_estimate(6710.0, 2500.0, worst_seen_mb=0.0)
    assert est == 2500.0 * 1.15 and worst == 2500.0
    # ...but never below the WORST peak actually seen this session
    est, worst = update_mem_estimate(est, 1000.0, worst_seen_mb=worst)
    assert est == 2500.0 * 1.15 and worst == 2500.0
    # no/zero peak reported -> estimate unchanged
    est2, worst2 = update_mem_estimate(1700.0, 0, worst_seen_mb=0.0)
    assert est2 == 1700.0 and worst2 == 0.0
    est3, worst3 = update_mem_estimate(1700.0, None, worst_seen_mb=0.0)
    assert est3 == 1700.0 and worst3 == 0.0


def test_classify_worker_death_kills_vs_errors():
    from python_bridge.remote.batch_runner import classify_worker_death
    assert "signal 9" in classify_worker_death(-9, "")
    # rc 137 = 128 + SIGKILL: since T-327 item 2 (16.09) the message names the signal and the cause from the
    # memory.events delta instead of the raw code - the old '"137" in ...' was red for twelve days (28.09)
    assert "signal 9" in classify_worker_death(137, "whatever")
    assert "NOT established" in classify_worker_death(137, "whatever")      # no delta - said, not guessed
    assert "MemoryError" in classify_worker_death(1, "Traceback...\nMemoryError")
    # an ordinary config error is NOT a kill
    assert classify_worker_death(1, "ValueError: bad config") is None
    assert classify_worker_death(0, "") is None
