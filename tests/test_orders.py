import numpy as np

from python_bridge.engine.orders import GridCycleResult, cycle_to_dict


def test_cycle_to_dict_stringifies_times():
    cycle = GridCycleResult(
        direction=1, levels=3,
        open_time=np.datetime64("2025-01-01T00:00:00"),
        close_time=np.datetime64("2025-01-02T12:30:00"),
        lifetime_hours=36.5, profit=42.5, closed=True, close_reason="tp",
    )
    d = cycle_to_dict(cycle)
    assert d == {
        "direction": 1, "levels": 3,
        "open_time": "2025-01-01T00:00:00", "close_time": "2025-01-02T12:30:00",
        "lifetime_hours": 36.5, "profit": 42.5, "closed": True,
        "close_reason": "tp",
        # T-172: lot-seconds joined the schema 30.08 (swap is charged per
        # lot-night, and the record carried no lot at all). None here
        # because this cycle was built without it - legacy cards look the
        # same and must stay readable.
        "lot_seconds": None,
    }


def test_cycle_to_dict_handles_still_open_cycle():
    cycle = GridCycleResult(
        direction=-1, levels=1,
        open_time=np.datetime64("2025-01-01T00:00:00"),
        close_time=None,
        lifetime_hours=0.0, profit=-3.2, closed=False,
    )
    d = cycle_to_dict(cycle)
    assert d["close_time"] is None
    assert d["closed"] is False
