"""Survivor-round driver (2026-07-20): expanding windows, only survivors
carry forward, resources auto-sized per round. run_jobs is mocked so the
test is pure orchestration logic (no engine/ssh)."""
from unittest.mock import patch

from python_bridge.loadtest.resource_model import Machine
from python_bridge.loadtest import survivor_rounds as sr

FARMNODE = Machine("farmnode", ram_mb=46000, cores=120)
LOCAL = Machine("local", ram_mb=32000, cores=16)


def _stopped(flag):
    return {"stop_out": {"outcome": {"stopped_out": flag}}}


def test_default_survives_reads_stop_out_flag():
    assert sr.default_survives(_stopped(False)) is True
    assert sr.default_survives(_stopped(True)) is False
    assert sr.default_survives({}) is True  # no stop-out block -> survives (test opted out)


def test_rounds_drop_the_dead_and_expand_the_window():
    jobs = {f"c{i}": {"grid_step_base_sell": 20 + i} for i in range(4)}
    windows = [("2024-04-01", "2024-07-01"), ("2024-01-01", "2024-07-01"),
               ("2023-07-01", "2024-07-01")]

    seen_windows = []
    seen_worker_counts = []

    def fake_run_jobs(round_jobs, symbol, d_from, d_to, flags, scratch,
                      local_workers=1, remote=None, **kw):
        seen_windows.append((d_from, d_to))
        seen_worker_counts.append((local_workers, remote.max_workers if remote else 0))
        # every job carries the round's window (driver re-stamped it)
        for j in round_jobs.values():
            assert j["__date_from__"] == d_from and j["__date_to__"] == d_to
        # round 0: c3 dies; round 1: c2 dies; round 2: everyone survives
        rnd = len(seen_windows) - 1
        dead = {0: {"c3"}, 1: {"c2"}}.get(rnd, set())
        results = {k: _stopped(k in dead) for k in round_jobs}
        return results, {}

    with patch("python_bridge.loadtest.survivor_rounds.run_jobs", side_effect=fake_run_jobs):
        survivors, history = sr.run_survivor_rounds(
            jobs, "EURUSD", windows, [LOCAL, FARMNODE], scratch="x", worker_flags=["--check-stop-out"])

    assert set(survivors) == {"c0", "c1"}                 # c2, c3 dropped
    assert [h["entered"] for h in history] == [4, 3, 2]   # field shrinks each round
    assert [h["survived"] for h in history] == [3, 2, 2]
    from datetime import datetime
    norm = [(datetime.fromisoformat(a).isoformat(), datetime.fromisoformat(b).isoformat())
            for a, b in windows]
    assert seen_windows == norm                           # windows expanded in order
    # the remote worker count is auto-sized and DROPS as the window grows
    remote_counts = [rc[1] for rc in seen_worker_counts]
    assert remote_counts[0] >= remote_counts[-1]


def test_stops_early_when_field_empties():
    jobs = {"c0": {"x": 1}}
    windows = [("2024-04-01", "2024-07-01"), ("2024-01-01", "2024-07-01")]

    def fake_run_jobs(round_jobs, *a, **kw):
        return {k: _stopped(True) for k in round_jobs}, {}  # everyone dies round 0

    with patch("python_bridge.loadtest.survivor_rounds.run_jobs", side_effect=fake_run_jobs):
        survivors, history = sr.run_survivor_rounds(
            jobs, "EURUSD", windows, [LOCAL, FARMNODE], scratch="x", worker_flags=[])
    assert survivors == {}
    assert len(history) == 1  # second round never ran (no survivors)


# --- viability pre-gate (task #18) ---------------------------------------

def _side(**over):
    base = dict(
        gap_control="no_gap",
        grid_step_base_pips_buy=20, grid_step_base_pips_sell=20,
        take_proffit_base_pips_buy=20, take_proffit_base_pips_sell=20,
        multi_lots_factor_base_buy=1.6, multi_lots_factor_base_sell=1.6,
        max_open_orders_base_buy=10, max_open_orders_base_sell=10,
        lots_base_buy=0.01, lots_base_sell=0.01)
    base.update(over)
    return base


def test_viability_pregate_drops_certified_dead_on_real_data():
    from datetime import datetime
    # DEAD: fat 2.0-lot 2x martingale, tight grid on a $500 deposit -> the grid
    # liquidates within ~20 pips, far inside the month's worst adverse run at
    # its 20-pip escape (~93p). ALIVE: 0.01 lot, no martingale, shallow ->
    # death distance far past anything the month produced.
    dead = _side(lots_base_buy=2.0, lots_base_sell=2.0,
                 multi_lots_factor_base_buy=2.0, multi_lots_factor_base_sell=2.0,
                 max_open_orders_base_buy=15, max_open_orders_base_sell=15,
                 grid_step_base_pips_buy=10, grid_step_base_pips_sell=10)
    alive = _side(lots_base_buy=0.01, lots_base_sell=0.01,
                  multi_lots_factor_base_buy=1.0, multi_lots_factor_base_sell=1.0,
                  max_open_orders_base_buy=3, max_open_orders_base_sell=3,
                  grid_step_base_pips_buy=50, grid_step_base_pips_sell=50)
    kept, dropped = sr.viability_pregate(
        {"dead": dead, "alive": alive}, "EURUSD",
        datetime(2024, 7, 1), datetime(2024, 8, 1),
        deposit=500.0, leverage=500, stop_out_pct=50.0)
    assert "dead" in dropped, (kept, dropped)
    assert "alive" in kept, (kept, dropped)


def test_pregate_removes_from_survivors_and_records_count():
    jobs = {"a": _side(), "b": _side(), "c": _side()}

    def fake_pregate(round_jobs, *a, **k):
        return ({kk: vv for kk, vv in round_jobs.items() if kk != "b"}, {"b": "certified death"})

    with patch.object(sr, "viability_pregate", side_effect=fake_pregate), \
         patch.object(sr, "run_jobs", return_value=(
             {"a": _stopped(False), "c": _stopped(False)}, {})):
        survivors, hist = sr.run_survivor_rounds(
            jobs, "EURUSD", [("2024-04-01", "2024-07-01")], [LOCAL],
            scratch="/tmp", worker_flags=[], pregate=True)
    assert "b" not in survivors and set(survivors) == {"a", "c"}
    assert hist[0]["pregated"] == 1
    assert hist[0]["entered"] == 2  # b never reached the sim
