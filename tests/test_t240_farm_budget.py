# -*- coding: utf-8 -*-
"""T-240: the operator's farm core budget is a file, and the instruments clamp to it."""
import datetime as dt
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _mod(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_budget_file_lifecycle(tmp_path):
    fb = _mod("farm_budget_t240", "scripts/farm_budget.py")
    p = str(tmp_path / "farm_budget.json")
    now = dt.datetime(2026, 9, 7, 1, 20)
    assert fb.slots(p, now) is None
    fb.set_budget(9, 8.0, "operator", p, now)
    assert fb.slots(p, now) == 9
    assert fb.clamp(60, p, now) == 9 and fb.clamp(3, p, now) == 3
    assert fb.slots(p, now + dt.timedelta(hours=9)) is None            # expired = no budget
    assert fb.clear(p) is True and fb.slots(p, now) is None


def test_monitor_clamps_cap_and_ceiling_to_budget():
    flm = _mod("flm_t240", "scripts/farm_load_monitor.py")
    assert flm.apply_budget(60, 72, budget=0) == (60, 72, None, None)   # 0 = no budget (None = look the file up)
    cap, ceiling, note, b = flm.apply_budget(60, 72, budget=9)
    assert (cap, ceiling, b) == (9, 9, 9) and "9 ядер" in note
    # a budget above the policy does not raise anything
    assert flm.apply_budget(4, 72, budget=9)[:2] == (4, 9)


def test_farm_at_budget_is_not_underload():
    """13 kamikaze runs on a 9-core budget: the old verdict said 47 free slots."""
    flm = _mod("flm_t240b", "scripts/farm_load_monitor.py")
    s = {"workers": 0, "kamikaze": 13, "queued_cfgs": 0, "mem_avail_gb": 170.0, "load1": 13.4, "cores": 120,
         "allowance": 60, "disk_pct": 58, "io_full_avg60": 0.0, "iowait_pct": 0.0, "probe": "test",
         "swap_used_mb": 0, "swap_total_mb": 0, "worker_cpu_pct": 95.0, "dead_names": [], "dead_runs": 0,
         "mem_some_avg60": 0.0, "oom_recent": 0, "stalled_runs": 0, "start": 0.0}
    d, note = flm.judge_with_budget(s, True, 60, 72, budget=9)
    assert not d["under"] and "на бюджете" in d["at_budget"] and "9 ядер" in note, d
    # without a budget the same farm is judged by the policy caps (13 of 60: the old verdict)
    d0, note0 = flm.judge_with_budget(s, True, 60, 72, budget=0)
    assert note0 is None and "at_budget" not in d0


def test_feeder_with_work_at_half_budget_is_fed_not_underfed():
    flm = _mod("flm_t240c", "scripts/farm_load_monitor.py")
    s = {"workers": 0, "kamikaze": 5, "queued_cfgs": 0, "mem_avail_gb": 175.0, "load1": 8.4, "cores": 120,
         "allowance": 60, "disk_pct": 58, "io_full_avg60": 0.0, "iowait_pct": 0.0, "probe": "test",
         "swap_used_mb": 0, "swap_total_mb": 0, "worker_cpu_pct": 95.0, "dead_names": [], "dead_runs": 0,
         "mem_some_avg60": 0.0, "oom_recent": 0, "stalled_runs": 0, "start": 0.0}
    d, _ = flm.judge_with_budget(s, True, 60, 72, budget=9)          # a launcher with work: fed
    assert not d["under"] and "добирает" in d["at_budget"], d
    d2, _ = flm.judge_with_budget(s, False, 60, 72, budget=9)        # no local work: diagnose is quiet anyway
    assert "at_budget" not in d2, d2                                  # ...and the budget rule did not fire
    s3 = dict(s, kamikaze=3)
    d3, _ = flm.judge_with_budget(s3, True, 60, 72, budget=9)        # below half the budget: still underfed
    assert d3["under"], d3


def test_pool_memory_ceiling_is_not_underload():
    flm = _mod("flm_t244", "scripts/farm_load_monitor.py")
    assert flm.pool_memory_bound({"pool_queue": 38, "pool_mem_waits": 7}) is not None
    assert flm.pool_memory_bound({"pool_queue": 0, "pool_mem_waits": 7}) is not None  # queue drained, ledger still refusing
    assert flm.pool_memory_bound({"pool_queue": 38, "pool_mem_waits": 0}) is None     # queued but not refused for memory
    assert flm.pool_memory_bound({"pool_queue": 0, "pool_mem_waits": 3}) is not None   # queue drained between waves, ledger still full
    assert flm.pool_memory_bound({"pool_queue": 0, "pool_mem_waits": 2}) is None
    assert flm.pool_memory_bound({}) is None
    assert "ПАМЯТИ" in flm.pool_memory_bound({"pool_queue": 5, "pool_mem_waits": 1})


def test_local_only_recompute_driver_is_not_a_farm_feeder():
    flm = _mod("flm_t221", "scripts/farm_load_monitor.py")
    cmd = ["python scripts/walk_forward.py --from-campaign X --recompute-oos --carry-over --oos-workers 3",
           "python scripts/walk_forward.py --from-campaign Y --objective passport --dry-run",
           "python scripts/walk_forward.py --from-campaign Z --objective passport"]
    assert flm.live_drivers(cmd) == ["walk_forward.py"]
